"""Verify workflow dependencies, both interfaces, and cached model inference."""
from pathlib import Path
import argparse
import contextlib
import importlib
import importlib.metadata as metadata
import io
import json
import os
import socket
import subprocess
import sys
import traceback
import tempfile

ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
output=args.output;output.mkdir(parents=True,exist_ok=True)
os.environ.update(QT_QPA_PLATFORM='offscreen',MPLBACKEND='Agg',MPLCONFIGDIR=str(output/'matplotlib'),
                  SEISBENCH_CACHE_ROOT=str(output/'model-cache'),NUMBA_CACHE_DIR=str(output/'numba'),OMP_NUM_THREADS='1')
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'launcher'))
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
import environment as backend
report={'python':sys.executable,'checks':{},'errors':{},'network_access_attempts':[],'network_access_details':[]}
active_check='initialization'
# Verification must never download weights or hide missing local resources.
def deny_network(*args,**kwargs):
    report['network_access_attempts'].append(active_check+': external connection blocked')
    report['network_access_details'].append({'check':active_check,'stack':traceback.format_stack(limit=8)})
    raise RuntimeError('Verification requires local files and must not access the network.')
socket.create_connection=deny_network;socket.socket.connect=deny_network;socket.getaddrinfo=deny_network

def check(name,call):
    global active_check
    active_check=name
    print('Checking '+name+'...',flush=True)
    try:call();report['checks'][name]=True
    except Exception:
        report['checks'][name]=False;report['errors'][name]=traceback.format_exc()
        print(report['errors'][name],flush=True)

def dependency_check():
    installed={canonicalize_name(d.metadata['Name']):d for d in metadata.distributions() if d.metadata.get('Name')}
    pending=[Requirement(row) for rows in backend.requirements().values() for row in rows];visited=set()
    while pending:
        requirement=pending.pop();name=canonicalize_name(requirement.name)
        if requirement.marker and not requirement.marker.evaluate({'extra':''}):continue
        if name not in installed:raise RuntimeError('Missing dependency: '+str(requirement))
        distribution=installed[name]
        if not requirement.specifier.contains(distribution.version,prereleases=True):
            raise RuntimeError(str(requirement)+' is not satisfied by '+distribution.version)
        context=(name,tuple(sorted(requirement.extras)))
        if context in visited:continue
        visited.add(context)
        for raw in distribution.requires or []:
            child=Requirement(raw)
            if child.marker and not any(child.marker.evaluate({'extra':extra}) for extra in (requirement.extras or {''})):continue
            child.marker=None;pending.append(child)
    result=subprocess.run([sys.executable,'-m','pip','check'],capture_output=True,text=True,timeout=40)
    (output/'pip-check.log').write_text(result.stdout+result.stderr)
    report['global_pip_check']='passed' if result.returncode==0 else 'unrelated_environment_issues'
    report['verified_dependency_count']=len({name for name,_ in visited})

def stage_imports():
    from seisbench.models import OBSTransformer
    if not callable(OBSTransformer.from_pretrained):raise RuntimeError('SeisBench OBSTransformer pretrained loader is unavailable.')
    for name in backend.IMPORTS:importlib.import_module(name)
    for name in ['pyquakeloc.cli','pyquakeloc.seisbench_runner','pyquakeloc.association_runner','pyquakeloc.gamma_runner',
                 'pyquakeloc.absolute_runner','pyquakeloc.cc_runner','pyquakeloc.ph2dt_runner','pyquakeloc.hypodd_adapter',
                 'pyquakeloc.bootstrap_adapter','pyquakeloc.adapters.magnitude']:
        importlib.import_module(name)
    sys.path.insert(0,str(ROOT/'pyquakeloc/engines/5_relocate'))
    for name in ['ph2dt.ph2dt','hypoDD.hypoDD','hypoDD.solvers.svd','hypoDD.solvers.lsqr']:importlib.import_module(name)

def absolute_spawn_check():
    folder=output/'absolute-spawn'
    result=subprocess.run([sys.executable,'-I',str(ROOT/'launcher/verify_absolute_workers.py'),
                           '--output',str(folder.resolve())],capture_output=True,text=True,timeout=120)
    (output/'absolute-spawn.log').write_text(result.stdout+result.stderr)
    if result.returncode:raise RuntimeError('Absolute location spawn check failed:\n'+result.stdout+result.stderr)
    report['absolute_spawn_verification']=json.loads((folder/'report.json').read_text())
    if not report['absolute_spawn_verification'].get('passed'):raise RuntimeError('Absolute worker verification did not pass.')


def numerical_check():
    import numpy as np
    from scipy.linalg import svd
    from scipy.sparse.linalg import lsqr
    import numba,torch
    torch.set_num_threads(1)
    a=np.array([[3.,1.],[1.,2.]]);u,s,v=svd(a)
    assert np.allclose(u@np.diag(s)@v,a)
    assert np.allclose(lsqr(a,np.array([4.,3.]))[0],[1.,1.])
    @numba.njit
    def add(a,b):return a+b
    assert add(2,3)==5 and torch.tensor([1.,2.]).sum().item()==3.
    from obspy import Trace
    assert Trace(np.arange(100,dtype=np.float64)).stats.npts==100
    import yaml
    assert yaml.safe_load('depth: 3.6\n')['depth']==3.6
    import matplotlib.pyplot as plt
    plt.plot([0,1],[0,1]);plt.savefig(output/'plot.png');plt.close()

def model_check():
    from offline_support import sha256
    source=ROOT/'data/model_weights'
    manifest=json.loads((source/'manifest.json').read_text())
    for name,digest in manifest['files'].items():
        if sha256(source/name)!=digest:raise RuntimeError('Cached model file is damaged: '+name)
    import numpy as np
    import torch
    from obspy import Trace,Stream,UTCDateTime
    from pyquakeloc.adapters.common import prepare_picker_cache
    from pyquakeloc.contracts import load_module
    from pyquakeloc.seisbench_runner import classify_with_heartbeat
    settings={'model':'PhaseNet','pretrained':'stead','device':'cpu','pretrained_cache_dir':None,
              'cache_dir':str(output/'model-cache')}
    prepare_picker_cache(settings)
    engine=load_module(ROOT/'pyquakeloc','engines/2_pick/run_seisbench.py','setup_verify_picker')
    model=engine.load_model(settings)
    with torch.no_grad():
        probabilities=model(torch.zeros((1,3,model.in_samples)))
    assert torch.isfinite(probabilities).all() and probabilities.shape[1]==3
    rng=np.random.default_rng(7);stream=Stream()
    for channel in ['BHZ','BHN','BHE']:
        stream+=Trace(rng.normal(0,.001,6200).astype(np.float32),header={'network':'XX','station':'TEST',
                      'channel':channel,'sampling_rate':100.,'starttime':UTCDateTime(2020,1,1)})
    picked=classify_with_heartbeat(model,stream,.05,batch_size=4,P_threshold=.5,S_threshold=.5)
    assert hasattr(picked,'picks')
    # Load and exercise the additional cached OBS weights without network access.
    obs_settings=dict(settings,model='OBSTransformer',pretrained='obst2024')
    obs_model=engine.load_model(obs_settings)
    with torch.no_grad():
        obs_probabilities=obs_model(torch.zeros((1,3,obs_model.in_samples)))
    assert len(obs_probabilities)==3 and all(torch.isfinite(p).all() and p.shape==(1,obs_model.in_samples) for p in obs_probabilities)
    obs_picked=classify_with_heartbeat(obs_model,stream,.05,batch_size=4,P_threshold=.5,S_threshold=.5)
    assert hasattr(obs_picked,'picks')
    report['cached_models_verified']=['PhaseNet/stead/v2','OBSTransformer/obst2024/v1']
    if report['network_access_attempts']:raise RuntimeError('The cached model attempted an external download.')

def interfaces_check():
    from PyQt5.QtWidgets import QApplication
    from app import MainWindow
    from launcher.terminal import TerminalApp
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput
    application=QApplication.instance() or QApplication([])
    window=MainWindow(ROOT);window.show();application.processEvents();window.close()
    with create_pipe_input() as pipe:
        terminal=TerminalApp(ROOT/'config/basic.yaml',input=pipe,output=DummyOutput())
        assert terminal.group_headers and terminal.nav
    # Exercise the real entry in a separate, isolated interpreter. Importing
    # MainWindow above alone can hide a missing startup search-path setup.
    with tempfile.TemporaryDirectory(prefix='interface-entry-',dir=output) as temporary:
        child_env=dict(os.environ)
        child_env.pop('PYTHONPATH',None);child_env.pop('PYTHONHOME',None)
        started=subprocess.run([sys.executable,'-I',str(ROOT/'launcher/app.py'),
            '--package',str(ROOT),'--screenshots',temporary],cwd=temporary,env=child_env,
            capture_output=True,text=True,timeout=60)
        if started.returncode:
            raise RuntimeError('Graphical entry failed from an isolated working directory:\n'+started.stdout+started.stderr)
        if not (Path(temporary)/'01_project.png').is_file():raise RuntimeError('Graphical entry did not finish opening the project')
        cli=subprocess.run([sys.executable,'-E','-s','-m','pyquakeloc','validate','--config',str(ROOT/'config/basic.yaml')],
            cwd=ROOT,env=child_env,capture_output=True,text=True,timeout=30)
        if cli.returncode:raise RuntimeError('Local package module entry failed:\n'+cli.stdout+cli.stderr)

for name,call in [('dependency consistency',dependency_check),('workflow stage imports',stage_imports),
                  ('numerical libraries',numerical_check),('absolute location spawn workers',absolute_spawn_check),('cached picker inference',model_check),
                  ('graphical and terminal interfaces',interfaces_check)]:check(name,call)
report['passed']=all(report['checks'].values()) and not report['network_access_attempts']
(output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
if not report['passed']:
    failed=[name for name,passed in report['checks'].items() if not passed]
    if failed:print('Failed checks: '+', '.join(failed),flush=True)
    if report['network_access_attempts']:print('Blocked verification network calls: '+str(len(report['network_access_attempts'])),flush=True)
    print('Verification details: '+str(output/'report.json'),flush=True)
print('Complete environment verification '+('passed.' if report['passed'] else 'failed.'),flush=True)
raise SystemExit(0 if report['passed'] else 1)
