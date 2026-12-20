"""Live installer status without invented percentages or third-party UI libraries."""
from __future__ import annotations
from pathlib import Path
import codecs,contextlib,os,re,selectors,signal,subprocess,sys,threading,time

ANSI=re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')
class Activity:
    def __init__(self,label,log,kind='generic',interval=1.):
        self.label=label;self.log=Path(log);self.kind=kind;self.interval=interval
        self.started=self.changed=self.last_output=time.monotonic();self.phase='Starting'
        self.lock=threading.RLock();self.stop=threading.Event();self.stream=None;self.thread=None
        self.warned=False
        self.tty=sys.stdout.isatty() and os.environ.get('TERM')!='dumb';self.last_print=0;self.last_phase=''
        try:self.offset=max(0,time.time()-float(os.environ.get('PYQUAKELOC_INSTALL_START_EPOCH',time.time())))
        except ValueError:self.offset=0
    def __enter__(self):
        self.log.parent.mkdir(parents=True,exist_ok=True);self.stream=self.log.open('a',encoding='utf-8')
        self.stream.write('\n=== '+self.label+' ===\n');self.stream.flush()
        print('Installation step: '+self.label+'\nLog: '+str(self.log),flush=True)
        self.render(force=True);self.thread=threading.Thread(target=self.pulse,daemon=True);self.thread.start();return self
    def feed(self,line):
        with self.lock:
            self.stream.write(line+'\n');self.stream.flush();self.last_output=time.monotonic()
            clean=ANSI.sub('',line).strip();low=clean.lower();phase=self.phase
            if self.kind=='pip':
                if 'installing collected packages' in low:phase='Installing packages'
                elif 'attempting uninstall' in low:phase='Updating dependencies'
                elif 'successfully installed' in low:phase='Finishing installation'
                elif 'downloading' in low:phase='Downloading packages'
                elif any(t in low for t in ['collecting ','metadata','looking at multiple versions','preparing metadata','resolving']):phase='Resolving dependencies'
                elif 'building wheel' in low:phase='Building a native package'
                elif 'requirement already satisfied' in low:phase='Checking installed packages'
            elif self.kind=='verify':
                if clean.startswith('Checking '):
                    phase=clean.removeprefix('Checking ').rstrip('. ')
                    phase={'workflow stage imports':'Stage imports','bundled PhaseNet inference':'PhaseNet inference','cached picker inference':'Picker inference','graphical and terminal interfaces':'Graphical / terminal UI'}.get(phase,phase)
                elif 'verification passed' in low:phase='All verification checks passed'
            if phase!=self.phase:self.phase=phase;self.changed=time.monotonic()
    def render(self,force=False):
        with self.lock:
            now=time.monotonic();idle=int(now-self.last_output)
            text=f'{self.label}: {self.phase} | step {int(now-self.started)}s | idle {idle}s | total {int(self.offset+now-self.started)}s'
            if idle>=30 and not self.warned:
                if self.tty:sys.stdout.write('\r\x1b[2K')
                print(f'Waiting: no new installer output for {idle}s. Log: {self.log}',flush=True);self.warned=True
            elif idle<30:self.warned=False
            if self.tty:
                import shutil
                width=max(30,shutil.get_terminal_size((100,30)).columns-1)
                sys.stdout.write('\r\x1b[2K'+text[:width]);sys.stdout.flush()
            elif force or self.phase!=self.last_phase or now-self.last_print>=15:
                print('[INSTALL] '+text,flush=True);self.last_print=now;self.last_phase=self.phase
    def pulse(self):
        while not self.stop.wait(self.interval):self.render()
    def __exit__(self,typ,value,tb):
        self.stop.set()
        if self.thread:self.thread.join(timeout=2)
        with self.lock:
            if self.tty:sys.stdout.write('\r\x1b[2K');sys.stdout.flush()
            self.stream.close()
        print(('Completed: ' if typ is None else 'FAILED: ')+self.label+f' | {int(time.monotonic()-self.started)}s',flush=True)
        if typ is not None:print('Details: '+str(self.log),file=sys.stderr,flush=True)

def run_logged(command,label,log,kind='pip',cwd=None):
    command=[str(x) for x in command]
    with Activity(label,log,kind) as activity:
        child=subprocess.Popen(command,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True,
            env=dict(os.environ,PYTHONUNBUFFERED='1',PIP_PROGRESS_BAR='off',PIP_DISABLE_PIP_VERSION_CHECK='1'))
        previous=None
        if threading.current_thread() is threading.main_thread():
            previous=signal.getsignal(signal.SIGTERM)
            def stop(signum,frame):raise KeyboardInterrupt('Installation stopped')
            signal.signal(signal.SIGTERM,stop)
        try:
            decoder=codecs.getincrementaldecoder('utf-8')('replace');buffer=''
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout,selectors.EVENT_READ)
                while selector.get_map():
                    for key,_ in selector.select(.2):
                        data=os.read(key.fileobj.fileno(),65536)
                        if not data:selector.unregister(key.fileobj);continue
                        buffer+=decoder.decode(data).replace('\r','\n')
                        while '\n' in buffer:
                            line,buffer=buffer.split('\n',1)
                            if line.strip():activity.feed(line)
            buffer+=decoder.decode(b'',final=True)
            if buffer.strip():activity.feed(buffer)
            code=child.wait()
            if code:
                tail='\n'.join(Path(log).read_text(errors='replace').splitlines()[-15:])
                raise RuntimeError(f'{label} failed (exit {code}). Log: {log}\n{tail}')
        except BaseException:
            if child.poll() is None:
                with contextlib.suppress(ProcessLookupError):os.killpg(child.pid,signal.SIGTERM)
                try:child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(ProcessLookupError):os.killpg(child.pid,signal.SIGKILL)
                    child.wait()
            raise
        finally:
            child.stdout.close()
            if previous is not None:signal.signal(signal.SIGTERM,previous)
