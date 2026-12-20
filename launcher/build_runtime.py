"""Assemble a relocatable Linux preview runtime from cached distribution files."""
from pathlib import Path
import shutil,subprocess,re,json,hashlib,os
import argparse,sys
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--python-prefix',type=Path,required=True,help='Python 3.12 prefix containing Qt5, PyQt5, packaging, prompt_toolkit and wcwidth')
parser.add_argument('--output',type=Path,default=Path(__file__).parent/'runtime')
args=parser.parse_args();source=args.python_prefix.resolve();root=args.output.resolve()
if source==root or source.is_relative_to(root):raise SystemExit('The build output must be separate from the source environment.')
root.mkdir(parents=True,exist_ok=True)
def copy(src,dst):
 dst.parent.mkdir(parents=True,exist_ok=True)
 shutil.copy2(src,dst,follow_symlinks=True)
# Python discovers its standard library relative to its own executable.
copy(source/'bin/python3.12',root/'bin/python')
stdlib=source/'lib/python3.12';target=root/'lib/python3.12'
shutil.copytree(stdlib,target,dirs_exist_ok=True,ignore=shutil.ignore_patterns('site-packages','__pycache__','test','tests','idlelib','turtledemo','*.pyc'))
site=target/'site-packages';site.mkdir(exist_ok=True)
for name in ['packaging','prompt_toolkit','wcwidth']:
 shutil.copytree(stdlib/'site-packages'/name,site/name,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
qt=site/'PyQt5';qt.mkdir(exist_ok=True)
for name in ['__init__.py','QtCore.abi3.so','QtGui.abi3.so','QtWidgets.abi3.so','QtTest.abi3.so','sip.cpython-312-x86_64-linux-gnu.so']:
 copy(stdlib/'site-packages/PyQt5'/name,qt/name)
for name in ['libqxcb.so','libqoffscreen.so','libqminimal.so']:
 copy(source/'plugins/platforms'/name,root/'plugins/platforms'/name)
# Font selection and XCB GL integrations are loaded dynamically by Qt.
for name in ['xcbglintegrations','platformthemes','imageformats']:
 if (source/'plugins'/name).is_dir():
  shutil.copytree(source/'plugins'/name,root/'plugins'/name,dirs_exist_ok=True)
copy(source/'ssl/cacert.pem',root/'ssl/cacert.pem')
(root/'bin/qt.conf').write_text('[Paths]\nPrefix=..\nPlugins=plugins\nLibraries=lib\n')
# Copy third-party libraries, retain operating-system glibc/driver libraries.
queue=list(root.rglob('*.so'))+[root/'bin/python'];seen=set();copied={}
while queue:
 file=queue.pop()
 if str(file) in seen:continue
 seen.add(str(file))
 # RPATHs refer to the equivalent source-prefix locations while building.
 original=source/file.relative_to(root)
 if not original.exists():original=file
 output=subprocess.run(['ldd',str(original)],capture_output=True,text=True).stdout
 for name,location in re.findall(r'^\s*(\S+) => (/\S+)',output,re.M):
  src=Path(location)
  if not str(src).startswith(str(source)+'/'):continue
  dst=root/'lib'/name
  if not dst.exists():
   copy(src,dst);queue.append(dst);copied[name]=str(src.resolve().relative_to(source))
# Preserve upstream licenses for all copied Conda artifacts; do not export user's records.
components=[]
selected={str(f.relative_to(root)) for f in root.rglob('*') if f.is_file() and not f.is_symlink()}
for meta in (source/'conda-meta').glob('*.json'):
 data=json.loads(meta.read_text());paths=set(data.get('files',[]))
 if not paths.intersection(selected):continue
 component={k:data.get(k) for k in ['name','version','build','license','channel']};components.append(component)
 cached=source/'pkgs'/meta.stem/'info/licenses'
 if cached.exists():shutil.copytree(cached,root/'licenses'/meta.stem,dirs_exist_ok=True)
(root/'BUILD.json').write_text(json.dumps({'purpose':'UI and setup runtime; not the scientific environment','platform':'Linux x86_64 glibc','python':'3.12.7','components':components,'copied_libraries':copied},indent=2)+'\n')
print('Runtime files:',len(list(root.rglob('*'))),'libraries:',len(copied))
