"""Environment discovery, targeted dependency repair and one-click setup."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor,as_completed
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
try:
    from .offline_support import bundled_folder, validate_bundle
except ImportError:
    from offline_support import bundled_folder, validate_bundle

ROOT=Path(__file__).resolve().parents[1]
RUNTIME=ROOT/'launcher/runtime'
IMPORTS=['numpy','pandas','scipy','yaml','jsonschema','obspy','pyproj','pyocto','pyrocko',
         'tqdm','matplotlib','utm','seisbench','gamma','sklearn','numba','torch',
         'PyQt5.QtWidgets','ruamel.yaml','prompt_toolkit']


def absolute(value):
    value=os.path.expandvars(os.path.expanduser(str(value)))
    if any(c in value for c in '\n\r\x00'):raise ValueError('A path must occupy one line.')
    return Path(os.path.abspath(value))


def python_path(value):
    p=absolute(value)
    if p.is_dir():p=p/'bin/python'
    if not p.is_file() or not os.access(p,os.X_OK):raise ValueError('Choose an executable Python or an environment folder.')
    return p  # Resolving symlinks here would discard a venv's identity.


def state_file():
    key=hashlib.sha256(str(ROOT).encode()).hexdigest()[:16]
    return absolute(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'pyquakeloc'/('environment-'+key+'.json')


def saved_environment():
    try:return json.loads(state_file().read_text())
    except (OSError,ValueError):return {}


def remembered_environments():
    """Read discovery history shared by all copies of the launcher."""
    paths=[]
    folder=state_file().parent
    for file in [folder/'environments.json',*sorted(folder.glob('environment-*.json'))]:
        try:
            data=json.loads(file.read_text())
            entries=data.get('python_paths',[]) if file.name=='environments.json' else [data.get('python')]
            if not isinstance(entries,list):continue
            for path in entries:
                if isinstance(path,str) and path and path not in paths:paths.append(path)
        except (OSError,ValueError,AttributeError,TypeError):continue
    return paths


def remember_environment(python):
    """Keep created/selected environments discoverable without binding them."""
    import fcntl
    python=str(python_path(python));folder=state_file().parent
    folder.mkdir(parents=True,exist_ok=True)
    with (folder/'environments.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        paths=remembered_environments()
        if python not in paths:paths.append(python)
        fd,temp=tempfile.mkstemp(prefix='.environments-',dir=folder)
        try:
            with os.fdopen(fd,'w') as out:json.dump({'python_paths':paths},out,indent=2);out.write('\n')
            os.replace(temp,folder/'environments.json')
        finally:
            if Path(temp).exists():Path(temp).unlink()


def verification_folder(python):
    return state_file().parent/'verification'/hashlib.sha256(str(python).encode()).hexdigest()[:16]


def saved_is_verified(record):
    if record.get('verification_version')!=2:return False
    try:
        report=json.loads((verification_folder(record['python'])/'report.json').read_text())
        return report.get('passed') is True
    except (KeyError,OSError,ValueError):return False


def selected_python(package=None):
    """Return the verified environment bound to this package, never a discovered guess."""
    root=Path(package).resolve() if package is not None else ROOT
    key=hashlib.sha256(str(root).encode()).hexdigest()[:16]
    record_file=state_file().parent/('environment-'+key+'.json')
    try:
        record=json.loads(record_file.read_text())
        if record.get('requirements')!=manifest_hash(root) or not saved_is_verified(record):return None
        return str(python_path(record['python']))
    except (OSError,ValueError,TypeError,KeyError):
        return None


def native_online_setup():
    return (ROOT/'setup_online.sh').is_file() and not (RUNTIME/'bin/python').is_file()


def default_environment():
    folder=absolute(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))/'pyquakeloc/envs'
    if native_online_setup():
        import platform
        machine=platform.machine().lower()
        subdir=('osx-arm64' if machine in ('arm64','aarch64') else 'osx-64') if sys.platform=='darwin' else ('linux-aarch64' if machine in ('arm64','aarch64') else 'linux-64')
        return folder/('v1.0-'+subdir)
    return folder/'v1.0'


def clean_env():
    env=dict(os.environ)
    for key in ['PYTHONHOME','PYTHONPATH','VIRTUAL_ENV','CONDA_PREFIX','QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH','LD_LIBRARY_PATH','SSL_CERT_FILE','SSL_CERT_DIR']:
        env.pop(key,None)
    if os.environ.get('PYQUAKELOC_ORIGINAL_LD_LIBRARY_PATH'):
        env['LD_LIBRARY_PATH']=os.environ['PYQUAKELOC_ORIGINAL_LD_LIBRARY_PATH']
    import ssl
    candidates=[Path('/etc/ssl/certs/ca-certificates.crt'),Path(ssl.get_default_verify_paths().cafile or '/nonexistent'),RUNTIME/'ssl/cacert.pem']
    system_ca=next((p for p in candidates if p.is_file()),None)
    if system_ca:env.setdefault('PIP_CERT',str(system_ca))
    if env.get('PIP_CERT'):env['SSL_CERT_FILE']=env['PIP_CERT']
    env.update(PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',PIP_DISABLE_PIP_VERSION_CHECK='1',MPLBACKEND='Agg')
    return env


def requirements():
    found={}
    def read(file):
        for line in file.read_text().splitlines():
            row=line.split('#',1)[0].strip()
            if not row:continue
            if row.startswith('-r '):read(file.parent/row[3:].strip());continue
            if row.startswith('./'):
                row='GMMA==1.15.0'
            req=Requirement(row)
            if req.marker is None or req.marker.evaluate():
                key=canonicalize_name(req.name)
                found.setdefault(key,[])
                if str(req) not in found[key]:found[key].append(str(req))
    read(ROOT/'requirements-complete.txt')
    return found


def assess(data):
    installed={canonicalize_name(k):v for k,v in data['packages'].items()}
    issues=[];satisfied=[]
    required=requirements();queue=[Requirement(row) for rows in required.values() for row in rows];visited=set()
    marker_environment={'python_version':'.'.join(map(str,data['version'][:2])),
                        'python_full_version':'.'.join(map(str,data['version']))}
    while queue:
        parent=queue.pop();name=canonicalize_name(parent.name);package=installed.get(name)
        if not package or not parent.specifier.contains(package['version'],prereleases=True):continue
        context=(name,tuple(sorted(parent.extras)))
        if context in visited:continue
        visited.add(context)
        for raw in package.get('requires',[]):
            child=Requirement(raw)
            if child.marker and not any(child.marker.evaluate(dict(marker_environment,extra=extra)) for extra in (parent.extras or {''})):continue
            child.marker=None;key=canonicalize_name(child.name);row=str(child)
            required.setdefault(key,[])
            if row not in required[key]:required[key].append(row)
            queue.append(child)
    for name,rows in required.items():
        version=installed.get(name,{}).get('version')
        ok=version is not None and all(Requirement(row).specifier.contains(version,prereleases=True) for row in rows)
        entry={'name':name,'installed':version,'required':', '.join(rows),
               'specifications':rows,'reason':'missing' if version is None else 'version mismatch'}
        (satisfied if ok else issues).append(entry)
    data.update(issues=issues,satisfied=satisfied,compatible=data['version'][:2]==[3,12])
    data['ready']=data['compatible'] and not issues
    data['repairable']=data['compatible'] and data.get('writable',False) and not data.get('externally_managed',False)
    return data


def inspect(python,imports=False):
    command=[str(python_path(python)),'-I',str(ROOT/'launcher/environment_probe.py')]
    if imports:command.append(json.dumps(IMPORTS))
    timeout=300 if imports else 30
    try:
        result=subprocess.run(command,env=clean_env(),cwd=ROOT,capture_output=True,text=True,timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        details=exc.stderr or ''
        if isinstance(details,bytes):details=details.decode(errors='replace')
        pending=[row for row in details.splitlines() if row.startswith('Checking import: ')]
        context=(' Last dependency: '+pending[-1].removeprefix('Checking import: ')+'.') if pending else ''
        raise RuntimeError(f'Environment inspection timed out after {timeout} seconds.{context} '
                           'Close other heavy jobs and retry the environment check. '
                           'The selected environment has not been changed.') from exc
    if result.returncode:raise RuntimeError((result.stderr.strip() or 'The interpreter could not be inspected.')[-2000:])
    return assess(json.loads(result.stdout))


def candidates():
    values=[]
    def add(p):
        if p and str(p) not in values:values.append(str(p))
    add(saved_environment().get('python'))
    for python in remembered_environments():add(python)
    for var in ['PYQUAKELOC_LAUNCHER_PYTHON','PYQUAKELOC_PYTHON']:
        add(os.environ.get(var))
    for var in ['VIRTUAL_ENV','CONDA_PREFIX']:
        if os.environ.get(var):add(Path(os.environ[var])/'bin/python')
    for name in ['python3.12','python3','python']:add(shutil.which(name))
    for candidate in ['/usr/bin/python3','/usr/local/bin/python3']:add(candidate)
    for prefix in ['.venv','venv']:add(ROOT/prefix/'bin/python')
    add(default_environment()/'bin/python')
    for prefix in ['anaconda3','miniconda3','miniforge3','mambaforge']:
        base=Path.home()/prefix;add(base/'bin/python')
        for p in sorted(base.glob('envs/*/bin/python')):add(p)
    for base in [Path.home()/'.conda/envs',Path.home()/'.virtualenvs']:
        for p in sorted(base.glob('*/bin/python')):add(p)
    registry=Path.home()/'.conda/environments.txt'
    if registry.is_file():
        for row in registry.read_text().splitlines():
            if row.strip() and not row.startswith('#'):add(Path(row.strip())/'bin/python')
    return [p for p in values if Path(p).is_file() and not Path(p).is_relative_to(RUNTIME)]


def discover():
    rows=[];seen=set()
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs=[pool.submit(inspect,p) for p in candidates()]
        for job in as_completed(jobs):
            try:row=job.result()
            except Exception:continue
            # Two executable names in one prefix represent the same environment.
            key=str(Path(row['prefix']).resolve())
            if key in seen:continue
            seen.add(key);rows.append(row)
    previous=saved_environment().get('python')
    return sorted(rows,key=lambda r:(r['python']!=previous,not r['ready'],not r['repairable'],not r['compatible'],len(r['issues']),r['prefix']))


def manifest_hash(root=None):
    root=Path(root) if root is not None else ROOT
    files=sorted(root.glob('requirements*.txt'))+[root/'launcher/requirements.txt',root/'launcher/component_lock.json',root/'launcher/online_components.py',root/'launcher/verify_environment.py']
    if (root/'data/model_weights/manifest.json').is_file():files.append(root/'data/model_weights/manifest.json')
    return hashlib.sha256(b''.join(str(f.relative_to(root)).encode()+b'\0'+f.read_bytes() for f in files)).hexdigest()


def bind(data):
    if not data['ready']:raise RuntimeError('The selected environment is incomplete.')
    errors={k:v for k,v in data.get('imports',{}).items() if v!='ok'}
    if errors or not data.get('imports'):raise RuntimeError('Full import verification has not passed: '+str(errors))
    if not data.get('verification',{}).get('passed'):raise RuntimeError('Complete workflow verification has not passed.')
    remember_environment(data['python'])
    record={'python':str(python_path(data['python'])),'version':data['version'],'requirements':manifest_hash(),
            'verification_version':2}
    destination=state_file();destination.parent.mkdir(parents=True,exist_ok=True)
    fd,temp=tempfile.mkstemp(prefix='.environment-',dir=destination.parent)
    try:
        with os.fdopen(fd,'w') as out:json.dump(record,out,indent=2);out.write('\n')
        os.replace(temp,destination)
    finally:
        if Path(temp).exists():Path(temp).unlink()
    if native_online_setup():(ROOT/'launcher/online_python.txt').write_text(record['python']+'\n')


class Cancelled(RuntimeError):pass


def run(command,emit=lambda row:None,stop=None):
    """Stream output and terminate the whole installer group on cancellation."""
    import selectors
    import codecs
    stop=stop or threading.Event()
    if stop.is_set():raise Cancelled('Installation cancelled.')
    process=subprocess.Popen([str(arg) for arg in command],cwd=ROOT,env=clean_env(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True)
    decoder=codecs.getincrementaldecoder('utf-8')('replace');buffer='';signalled=None
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout,selectors.EVENT_READ)
        while selector.get_map():
            if stop.is_set():
                if signalled is None:
                    signalled=time.monotonic()
                    try:os.killpg(process.pid,signal.SIGINT)
                    except ProcessLookupError:pass
                elif time.monotonic()-signalled>5:
                    try:os.killpg(process.pid,signal.SIGKILL)
                    except ProcessLookupError:pass
            for key,_ in selector.select(.1):
                chunk=os.read(key.fileobj.fileno(),65536)
                if not chunk:selector.unregister(key.fileobj);continue
                buffer+=decoder.decode(chunk)
                while '\n' in buffer:
                    row,buffer=buffer.split('\n',1);emit(row.rstrip('\r'))
    process.wait()
    if buffer:emit(buffer)
    if stop.is_set():raise Cancelled('Installation cancelled. The previous environment remains selected.')
    if process.returncode:raise RuntimeError('Installation command failed. Review the log and retry.')


@contextmanager
def installation_lock(target):
    import fcntl
    lockdir=Path(tempfile.gettempdir())/('pyquakeloc-environment-'+str(os.getuid()));lockdir.mkdir(exist_ok=True,mode=0o700)
    name=hashlib.sha256(str(absolute(target).resolve()).encode()).hexdigest()
    with (lockdir/name).open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('Another installation is already using this environment.')
        yield


def prepare_new(folder,emit,stop):
    target=absolute(folder);marker=target/'.pyquakeloc-managed'
    if target.exists() and not target.is_dir():raise ValueError('The environment path is not a directory.')
    if target.exists() and any(target.iterdir()) and not marker.is_file():
        raise ValueError('The new environment folder must be empty. Choose existing environment to reuse it.')
    real_target=target.resolve();real_root=ROOT.resolve();real_runtime=RUNTIME.resolve()
    if real_root==real_target or real_root.is_relative_to(real_target) or real_target.is_relative_to(real_runtime):
        raise ValueError('Choose a separate environment folder.')
    target.mkdir(parents=True,exist_ok=True)
    if target.is_symlink():raise ValueError('Choose a real environment directory, not a symbolic link.')
    marker.write_text('PyQuakeLoc dedicated environment 1.0\n')
    base=target/'.python'
    if not (base/'COMPLETE').exists():
        emit('Preparing the included Python 3.12 runtime...')
        # Copying the base keeps this environment usable after moving the program.
        shutil.copytree(RUNTIME,base,dirs_exist_ok=True,symlinks=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        (base/'COMPLETE').write_text('ready\n')
    python=target/'bin/python'
    if not python.exists():run([base/'bin/python','-I','-m','venv',target],emit,stop)
    remember_environment(python)
    return python


def install_native_online(mode,choice,index,emit,progress,stop,python_channel='official'):
    """Only an explicit install action reaches this function."""
    target=choice if mode=='new' else python_path(choice).parent.parent
    previous_phase=['']
    original_emit=emit
    def stage_emit(line):
        phase=''
        if line.startswith('[INSTALL] '):phase=line[len('[INSTALL] '):].split(' | ',1)[0]
        elif line.startswith('Installation step: '):phase=line[len('Installation step: '):]
        if phase and phase!=previous_phase[0]:
            previous_phase[0]=phase;progress(20,phase)
        original_emit(line)
    emit=stage_emit
    if not index:index='https://pypi.org/simple'
    with installation_lock(target):
        if mode=='new':
            progress(5,'Preparing native Python')
            run(['/bin/bash',ROOT/'setup_online.sh','--env',choice,'--python-only','--python-channel',python_channel],emit,stop)
            python=choice/'bin/python'
        else:python=python_path(choice)
        data=inspect(python)
        if not data['compatible']:raise ValueError('Choose a Python 3.12 environment.')
        if data['externally_managed']:raise ValueError('Choose a user-owned environment, not OS-managed Python.')
        if data['ready']:
            emit('Dependencies already satisfy the requirements. Verifying without installation.')
            return verify_and_bind(python,emit,progress,stop)
        if not data['writable']:raise ValueError('Choose a writable environment.')
        progress(20,'Installing missing or incompatible online dependencies')
        report=verification_folder(python)/'online-install'
        command=[python,'-E','-s',ROOT/'ci/install_online.py','--report',report]
        if index:command+=['--index-url',index]
        run(command,emit,stop)
        data=inspect(python,imports=True)
        detail=json.loads((verification_folder(python)/'report.json').read_text())
        if not data['ready'] or not detail.get('passed'):raise RuntimeError('Online installation did not pass verification.')
        data['verification']=detail
        progress(100,'Environment ready')
        return data


def install(mode,choice,index='',wheels='',emit=lambda row:None,progress=lambda value,text:None,stop=None,python_channel='official'):
    stop=stop or threading.Event();choice=absolute(choice)
    if mode not in ['new','existing']:raise ValueError('Choose existing or new environment.')
    if index and wheels:raise ValueError('Use a package index or an offline folder, not both.')
    if index and not index.startswith(('https://','http://')):raise ValueError('The package index must be an HTTP(S) URL.')
    if wheels and not absolute(wheels).is_dir():raise ValueError('The offline wheel folder does not exist.')
    if wheels and not any(absolute(wheels).glob('*.whl')):
        raise ValueError('No offline dependency wheels were found. Select the full offline package folder.')
    if not wheels and native_online_setup():return install_native_online(mode,choice,index,emit,progress,stop,python_channel)
    offline=validate_bundle(absolute(wheels),emit,stop) if wheels else None
    target=choice if mode=='new' else python_path(choice).parent.parent
    with installation_lock(target):
        logfile=state_file().parent/'installation.log';logfile.parent.mkdir(parents=True,exist_ok=True)
        with logfile.open('a',encoding='utf-8') as log:
            def write(row):log.write(row+'\n');log.flush();emit(row)
            progress(5,'Preparing Python')
            python=prepare_new(choice,write,stop) if mode=='new' else python_path(choice)
            data=inspect(python)
            if not data['compatible']:raise ValueError('This workflow requires Python 3.12. Existing Python is not replaced; choose a compatible environment or create a new one.')
            if data['externally_managed']:raise ValueError('This is an OS-managed Python. Select a user environment or create a dedicated one.')
            if not data['writable']:raise ValueError('The selected environment is not writable. Choose a user-owned environment.')
            progress(20,'Checking dependencies')
            # No --upgrade: pip retains already-satisfying packages and resolves necessary changes.
            source=['--no-index','--no-cache-dir','--find-links',str(absolute(wheels))] if wheels else (['--index-url',index] if index else [])
            if data['issues']:
                (verification_folder(data['python'])/'report.json').unlink(missing_ok=True)
                force_roots=set()
                for issue in data['issues']:write(issue['name']+': '+issue['reason'])
                if not any(canonicalize_name(k)=='pip' for k in data['packages']):
                    run([python,'-I','-m','ensurepip'],write,stop)
                if any(issue['name']=='torch' for issue in data['issues']) and not wheels:
                    progress(25,'Installing CPU PyTorch')
                    torch_requirement='torch>=2.2,<3'
                    if mode=='new':
                        torch_requirement=next(line.strip() for line in (ROOT/'requirements-verified.txt').read_text().splitlines() if line.startswith('torch=='))
                    run([python,'-I','-m','pip','install','--no-deps','--prefer-binary','--index-url','https://download.pytorch.org/whl/cpu',torch_requirement],write,stop)
                    force_roots.add('torch')
                data=inspect(python)
                progress(40,'Installing missing or incompatible dependencies')
                pending={issue['name'] for issue in data['issues']}|force_roots
                if pending and offline and mode=='new':
                    run([python,'-I','-m','pip','install',*source,'--require-hashes','-r',absolute(wheels)/'requirements.lock'],write,stop)
                elif pending:
                    with tempfile.TemporaryDirectory(prefix='pyquakeloc-dependencies-') as temporary:
                        # Constraints preserve every supported version range while pip
                        # receives only roots that are missing or incompatible.
                        temporary=Path(temporary);constraint_file=temporary/'constraints.txt';request_file=temporary/'missing.txt'
                        required=requirements()
                        for issue in data['issues']:
                            required.setdefault(issue['name'],issue['specifications'])
                        if mode=='new' and not wheels:
                            pending=set(required)
                        constraint_file.write_text('\n'.join(row for rows in required.values() for row in rows)+'\n')
                        requests=[];projects=[]
                        for name in sorted(pending):
                            requests.extend(required[name])
                        request_file.write_text('\n'.join(requests)+'\n')
                        constraints=['-c',ROOT/'requirements-verified.txt'] if mode=='new' and not wheels else []
                        run([python,'-I','-m','pip','install','--prefer-binary',*source,*constraints,'-c',constraint_file,'-r',request_file,*projects],write,stop)
            progress(85,'Verifying the complete environment')
            if stop.is_set():raise Cancelled('Installation cancelled.')
            verified=inspect(python,imports=True)
            if not verified['ready']:raise RuntimeError('Some dependencies still do not meet the required versions.')
            broken={k:v for k,v in verified['imports'].items() if v!='ok'}
            if broken:raise RuntimeError('Dependency import errors: '+json.dumps(broken))
            if stop.is_set():raise Cancelled('Installation cancelled.')
            verified=complete_verification(verified,write,progress,stop)
            bind(verified);progress(100,'Environment ready');write('Environment ready: '+str(python))
            return verified


def complete_verification(data,emit=lambda row:None,progress=lambda value,text:None,stop=None):
    if not data['ready']:raise RuntimeError('Required dependencies are still missing or incompatible.')
    progress(86,'Checking online components')
    preparation=[data['python'],'-I',ROOT/'launcher/online_components.py']
    if os.environ.get('PQL_CHECK_ONLY')=='1':preparation.append('--check')
    run(preparation,emit,stop)
    progress(90,'Verifying workflow, interfaces and model inference')
    folder=verification_folder(data['python'])
    folder.mkdir(parents=True,exist_ok=True)
    (folder/'report.json').unlink(missing_ok=True)
    report_path=folder/'report.json'
    emit('Verification report: '+str(report_path))
    recent=[]
    def record_line(line):
        recent.append(line)
        if len(recent)>40:recent.pop(0)
        if line.startswith('Checking '):progress(90,'Verifying '+line[len('Checking '):].rstrip('. '))
        emit(line)
    failure=None
    try:run([data['python'],'-I',ROOT/'launcher/verify_environment.py','--output',folder],record_line,stop)
    except Cancelled:raise
    except RuntimeError as error:failure=error
    try:report=json.loads(report_path.read_text())
    except (OSError,ValueError) as error:
        tail='\n'.join(recent[-15:])
        raise RuntimeError('Verification stopped before a valid report was written. Report: '+str(report_path)+'\nRecent output:\n'+tail) from (failure or error)
    if failure or not report.get('passed'):
        failed=[name for name,passed in report.get('checks',{}).items() if not passed]
        details=['Complete environment verification failed.', 'Report: '+str(report_path)]
        if failed:details.append('Failed checks: '+', '.join(failed))
        for name,error in report.get('errors',{}).items():details.append(name+':\n'+str(error))
        if report.get('network_access_attempts'):
            details.append('Blocked verification network attempts: '+str(len(report['network_access_attempts'])))
        if not failed and not report.get('errors') and not report.get('network_access_attempts'):
            details.append('The verification process returned an error; recent output:\n'+'\n'.join(recent[-15:]))
        raise RuntimeError('\n'.join(details)) from failure
    data['verification']=report
    return data


def verify_and_bind(python,emit=lambda row:None,progress=lambda value,text:None,stop=None):
    emit('Checking imports in the selected Python environment...')
    inspected = inspect(python, imports=True)
    data = complete_verification(inspected, emit, progress, stop)
    bind(data)
    return data


def open_application(python,terminal=False,args=()):
    python=python_path(python)
    if terminal:
        command=[str(python),'-m','pyquakeloc','interactive',*args]
    else:
        entry='macos_gui.py' if sys.platform=='darwin' else 'app.py'
        command=[str(python),str(ROOT/'launcher'/entry),'--package',str(ROOT),*args]
    return subprocess.Popen(command,cwd=ROOT,env=clean_env())
