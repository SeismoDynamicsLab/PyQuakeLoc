"""Native platform smoke checks. Linux controls never count as macOS execution."""
from pathlib import Path
import argparse,hashlib,json,os,platform,subprocess,sys,traceback,time,pty,fcntl,struct,termios,select
ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT/'test-results/probe');p.add_argument('--linux-control',action='store_true');a=p.parse_args();a.output=a.output.resolve();a.output.mkdir(parents=True,exist_ok=True)
report={'system':platform.system(),'architecture':platform.machine(),'python':sys.version,'native_macos':sys.platform=='darwin','scope':'Dependency, imports, cached model inference, interface smoke checks; not a real-waveform complete workflow or human desktop review.','checks':{},'errors':{}}
def check(name,call):
 try:call();report['checks'][name]=True
 except Exception:report['checks'][name]=False;report['errors'][name]=traceback.format_exc();print(report['errors'][name],flush=True)
def platform_check():
 if not report['native_macos'] and not a.linux_control:raise RuntimeError('A macOS runner is required. Linux emulation / a mocked platform does not count.')
 if sys.version_info[:2]!=(3,12):raise RuntimeError('Python 3.12 required.')
def snapshot():
 for name,digest in json.loads((ROOT/'source_files.sha256.json').read_text()).items():
  assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
 protected=json.loads((ROOT/'pyquakeloc/numerical_files.sha256.json').read_text())
 for name,h in protected.items():assert hashlib.sha256((ROOT/'pyquakeloc/engines'/name).read_bytes()).hexdigest()==h,name
 report['numerical_source_files']=len(protected)
def syntax():
 paths=list((ROOT/'pyquakeloc').rglob('*.py'))+list((ROOT/'launcher').glob('*.py'))
 for file in paths:compile(file.read_bytes(),str(file),'exec')
 report['compiled_source_files']=len(paths)
def cli():
 for args in [['--version'],['validate','--config',str(ROOT/'config/basic.yaml')]]:
  child=subprocess.run([sys.executable,'-E','-s','-m','pyquakeloc',*args],cwd=ROOT,capture_output=True,text=True,timeout=50)
  assert child.returncode==0,child.stdout+child.stderr
  if args==['--version']:assert child.stdout.strip()=='1.0.0'
def full_verifier():
 env=dict(os.environ,QT_QPA_PLATFORM='offscreen',MPLBACKEND='Agg',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
 child=subprocess.run([sys.executable,str(ROOT/'launcher/verify_environment.py'),'--output',str(a.output/'environment')],cwd=ROOT,env=env,capture_output=True,text=True,timeout=600)
 (a.output/'environment.log').write_text(child.stdout+child.stderr)
 assert child.returncode==0,(child.stdout+child.stderr)[-5000:]
 result=json.loads((a.output/'environment/report.json').read_text());assert result['passed']
 report['environment_checks']=result['checks']
def graphical_screenshots():
 env=dict(os.environ,QT_QPA_PLATFORM='offscreen',MPLBACKEND='Agg')
 screenshots=a.output/'graphical-screenshots';screenshots.mkdir(exist_ok=True)
 child=subprocess.run([sys.executable,'-I',str(ROOT/'launcher/app.py'),'--package',str(ROOT),'--screenshots',str(screenshots)],cwd=a.output,env=env,capture_output=True,text=True,timeout=90)
 (a.output/'graphical-entry.log').write_text(child.stdout+child.stderr)
 assert child.returncode==0,child.stdout+child.stderr
 assert (screenshots/'01_project.png').is_file()
def tui():
 master,slave=pty.openpty();fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',40,132,0,0))
 child=subprocess.Popen([sys.executable,'-E','-s','-u','-m','pyquakeloc','interactive','--config',str(ROOT/'config/basic.yaml')],cwd=ROOT,env=dict(os.environ,TERM='xterm-256color'),stdin=slave,stdout=slave,stderr=slave,start_new_session=True)
 os.close(slave);data=b'';deadline=time.monotonic()+25
 try:
  while time.monotonic()<deadline:
   ready,_,_=select.select([master],[],[],.1)
   if ready:
    try:data+=os.read(master,65536)
    except OSError:break
   if b'PyQuakeLoc 1.0' in data and b'Basic settings' in data:break
  assert b'PyQuakeLoc 1.0' in data and b'Basic settings' in data,data[-2500:].decode(errors='replace')
  os.write(master,b'\x11');deadline=time.monotonic()+10
  while child.poll() is None and time.monotonic()<deadline:
   ready,_,_=select.select([master],[],[],.1)
   if ready:
    try:data+=os.read(master,65536)
    except OSError:break
  assert child.wait(timeout=3)==0
 finally:
  if child.poll() is None:child.kill();child.wait()
  os.close(master);(a.output/'terminal.ansi').write_bytes(data)
for name,call in [('native platform',platform_check),('original source integrity',snapshot),('Python syntax',syntax),('CLI version and configuration',cli),('complete environment verifier',full_verifier),('graphical entry and saved screenshots',graphical_screenshots),('terminal starts and exits in PTY',tui)]:check(name,call)
report['passed']=all(report['checks'].values());report['macos_test_passed']=report['native_macos'] and report['passed']
(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2));raise SystemExit(0 if report['passed'] else 1)
