"""Install native online dependencies into an explicitly selected Python 3.12."""
from pathlib import Path
import contextlib, shutil, tempfile
import argparse, hashlib, importlib.metadata as md, json, os, platform, subprocess, sys, sysconfig, time
ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser();p.add_argument('--report',type=Path,default=ROOT/'test-results/online-install');p.add_argument('--index-url',default='https://pypi.org/simple',help='Optional online package index');p.add_argument('--verify-only',action='store_true',help='Verify and bind an installed environment without pip or downloads');a=p.parse_args()
a.report=a.report.expanduser().resolve()
a.report.mkdir(parents=True,exist_ok=True)
report={'verification_only':a.verify_only,'system':platform.system(),'machine':platform.machine(),'python':sys.executable,'python_version':platform.python_version(),'started':time.time(),'commands':[],'passed':False,'macos_runtime_validated':False}
sys.path.insert(0,str(ROOT/'launcher'))
from install_progress import Activity,run_logged

@contextlib.contextmanager
def native_build_options():
    """Keep build workarounds local to the dependency installation subprocess."""
    with contextlib.ExitStack() as cleanup:
        options = []
        if platform.system() == 'Linux' and platform.machine().lower() in ('arm64', 'aarch64'):
            # Pyrocko imports pkg_resources in its isolated source build.
            constraint = a.report / 'build-constraints.txt'
            constraint.write_text('setuptools>=68,<82\n')
            options = ['--build-constraint', constraint]
        if ' ' in sys.base_prefix:
            # Conda embeds an unquoted -isystem prefix in Python's compiler flags.
            # Reassemble only the exact prefix split by setuptools.
            folder = Path(cleanup.enter_context(tempfile.TemporaryDirectory()))
            tools = ('clang', 'clang++') if platform.system() == 'Darwin' else ('gcc', 'g++', 'cc', 'c++')
            for tool in tools:
                compiler = shutil.which(tool)
                if not compiler:
                    continue
                wrapper = folder / tool
                wrapper.write_text(
                    '#!/usr/bin/python3\nimport os, sys\n'
                    f'compiler = {compiler!r}\nprefix = {sys.base_prefix!r}\n'
                    'args = sys.argv[1:]\n'
                    'for suffix in ("/include", "/lib", "/compiler_compat"):\n'
                    '    path = prefix + suffix\n'
                    '    parts = path.split()\n'
                    '    for i in range(len(args) - 1, -1, -1):\n'
                    '        if args[i].endswith(parts[0]) and args[i+1:i+len(parts)] == parts[1:]:\n'
                    '            args[i:i+len(parts)] = [args[i][:-len(parts[0])] + path]\n'
                    'os.execv(compiler, [compiler] + args)\n'
                )
                wrapper.chmod(0o700)
                # Some build backends invoke the configured compiler by absolute path.
                variable = {'gcc': 'CC', 'g++': 'CXX'}.get(tool)
                if variable and variable not in os.environ:
                    os.environ[variable] = tool
                    cleanup.callback(os.environ.pop, variable, None)
            cleanup.callback(os.environ.__setitem__, 'PATH', os.environ['PATH'])
            os.environ['PATH'] = str(folder) + os.pathsep + os.environ['PATH']
        yield options

def run(args,label):
    cmd=[str(x) for x in args];report['commands'].append(cmd)
    log=a.report/('step-'+str(len(report['commands']))+'.log')
    run_logged(cmd,label,log,'pip',cwd=ROOT)
try:
    if sys.version_info[:2]!=(3,12):raise RuntimeError('Select Python 3.12; use setup_online.sh --env PATH to create one.')
    if platform.system() not in ('Linux','Darwin'):raise RuntimeError('This test installer supports Linux and macOS only.')
    managed=Path(sysconfig.get_path('stdlib'))/'EXTERNALLY-MANAGED'
    if managed.exists() and sys.prefix==sys.base_prefix:raise RuntimeError('Choose a user environment; do not install into an OS-managed Python.')
    if a.index_url and not a.index_url.startswith(('https://','http://')):raise RuntimeError('The package index must be an HTTP(S) URL.')
    source=['--index-url',a.index_url] if a.index_url else []
    network=['--timeout',os.environ.get('PIP_TIMEOUT',os.environ.get('PIP_DEFAULT_TIMEOUT','30')),'--retries',os.environ.get('PIP_RETRIES','3')]
    report['pip_index']=a.index_url or os.environ.get('PIP_INDEX_URL','pip configured default')
    print('Python package index: '+report['pip_index'],flush=True)
    sys.path[:0]=[str(ROOT),str(ROOT/'launcher')]
    already_ready=False
    try:
        import environment as candidate_backend
        with Activity('[3/5] Check dependencies',a.report/'dependency-check.log'):
            already_ready=candidate_backend.inspect(sys.executable)['ready']
    except (ImportError,OSError,RuntimeError,ValueError):pass
    if already_ready:print('Dependencies already satisfy the requirements; verification only.',flush=True)
    if not a.verify_only and not already_ready:
        run([sys.executable,'-m','pip','install','--prefer-binary',*network,*source,'pip>=25.3' if platform.system()=='Linux' and platform.machine().lower() in ('arm64','aarch64') else 'pip>=24','setuptools>=68,<82','wheel','packaging'],'[3/5] Install tools')
        from packaging.requirements import Requirement
        req=Requirement('torch>=2.2,<3')
        try:torch_ok=req.specifier.contains(md.version('torch'))
        except md.PackageNotFoundError:torch_ok=False
        if not torch_ok and platform.system()=='Linux' and platform.machine().lower() in ('x86_64','amd64'):
            run([sys.executable,'-m','pip','install','--prefer-binary',*network,'--index-url','https://download.pytorch.org/whl/cpu',str(req)],'[3/5] PyTorch')
        # macOS uses its own PyPI wheels. No Linux version lock, +cpu pin or offline wheels.
        with native_build_options() as options:
            run([sys.executable,'-m','pip','install','--prefer-binary',*network,*source,*options,'--report',a.report/'pip-install.json','-r',ROOT/'requirements-complete.txt'],'[3/5] Dependencies')
        (a.report/'pip-freeze.txt').write_text(subprocess.check_output([sys.executable,'-m','pip','freeze'],text=True))
    sys.path[:0]=[str(ROOT),str(ROOT/'launcher')]
    import environment
    os.environ['PQL_COMPONENT_INDEX']=a.index_url
    cmd=[sys.executable,'-I',ROOT/'launcher/online_components.py']
    if a.verify_only and os.environ.get('PQL_PREPARE_RESOURCES')!='1':cmd.append('--check')
    run(cmd,'[3/5] Location engines and model weights')
    os.environ['PQL_CHECK_ONLY']='1'
    report['verification_folder']=str(environment.verification_folder(sys.executable))
    with Activity('[4/5] Verification',a.report/'verification.log','verify') as activity:
        verified=environment.verify_and_bind(sys.executable,emit=activity.feed)
    report['environment_verification']=verified.get('verification',{})
    report['verification_folder']=str(environment.verification_folder(sys.executable))
    report['passed']=environment.saved_is_verified(environment.saved_environment())
    report['macos_runtime_validated']=platform.system()=='Darwin' and report['passed']
    if not report['passed']:raise RuntimeError('Environment verification did not pass.')
    (ROOT/'launcher/online_python.txt').write_text(sys.executable+'\n')
    print('[5/5] Verified interpreter saved. Ready.',flush=True)
except Exception as e:
    import traceback
    report['error']=str(e);report['traceback']=traceback.format_exc()
    if report.get('verification_folder'):
        details=Path(report['verification_folder'])/'report.json'
        try:report['environment_verification']=json.loads(details.read_text())
        except (OSError,ValueError):pass
    print(report['traceback'],file=sys.stderr)
finally:
    report['finished']=time.time();(a.report/'report.json').write_text(json.dumps(report,indent=2)+'\n')
print('Complete environment verified.' if report['passed'] else 'Installation / verification failed.',flush=True)
raise SystemExit(0 if report['passed'] else 1)
