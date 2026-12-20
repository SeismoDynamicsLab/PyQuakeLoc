#!/usr/bin/env bash
set -euo pipefail
script_dir="${BASH_SOURCE[0]%/*}"
if [[ "$script_dir" == "${BASH_SOURCE[0]}" ]]; then script_dir=.; fi
package_dir="$(cd -- "$script_dir" && pwd)"
if [[ ! -f "$package_dir/launcher/verify_environment.py" || ! -f "$package_dir/requirements.txt" ]]; then
 printf '%s\n' 'Upload repair.sh into the PyQuakeLoc-v1.0-test program folder, then run bash repair.sh.' >&2;exit 2
fi
selected_python="${1:-${PYQUAKELOC_PYTHON:-}}"
if [[ -z "$selected_python" && -r "$package_dir/launcher/online_python.txt" ]]; then
 IFS= read -r selected_python < "$package_dir/launcher/online_python.txt" || true
fi
if [[ -z "$selected_python" ]]; then
 install_report="$package_dir/test-results/online-install/report.json"
 if [[ -r "$install_report" ]]; then
  if command -v python3 >/dev/null 2>&1; then
   selected_python="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("python", ""))' "$install_report" 2>/dev/null || true)"
  else
   selected_python="$(sed -n 's/^[[:space:]]*"python"[[:space:]]*:[[:space:]]*"\(.*\)"[,]*[[:space:]]*$/\1/p' "$install_report" | head -n 1)"
  fi
 fi
fi
if [[ -z "$selected_python" ]]; then
 case "$(uname -s):$(uname -m)" in
  Linux:x86_64|Linux:amd64) platform_subdir=linux-64 ;;
  Linux:aarch64|Linux:arm64) platform_subdir=linux-aarch64 ;;
  Darwin:x86_64) platform_subdir=osx-64 ;;
  Darwin:arm64) platform_subdir=osx-arm64 ;;
  *) printf '%s\n' 'Cannot detect the installed environment. Supply its Python as the first argument.' >&2;exit 2 ;;
 esac
 selected_python="${XDG_DATA_HOME:-$HOME/.local/share}/pyquakeloc/envs/v1.0-$platform_subdir/bin/python"
fi
[[ -x "$selected_python" ]] || { printf 'Installed Python not found: %s\n' "$selected_python" >&2;exit 2; }
unset PYTHONHOME PYTHONPATH
printf 'Using installed environment: %s\n' "$selected_python"
# Patch only our installer constraints. Scientific parameters and engines are untouched.
"$selected_python" -E -s - "$package_dir" <<'PY'
from pathlib import Path
import sys,json,hashlib
root=Path(sys.argv[1]);installer=root/'ci/install_online.py'
if installer.exists():
 s=installer.read_text()
 if "'setuptools>=68'" in s:installer.write_text(s.replace("'setuptools>=68'","'setuptools>=68,<82'"))
p=root/'requirements.txt';s=p.read_text()
if 'setuptools>=68,<82' not in s:
 p.write_text(s+'\n# ObsPy 1.4.x requires pkg_resources from setuptools before 82.\nsetuptools>=68,<82\n')
manifest=root/'source_files.sha256.json'
if manifest.is_file():
 data=json.loads(manifest.read_text())
 for name in ['ci/install_online.py','requirements.txt']:
  if name in data:data[name]=hashlib.sha256((root/name).read_bytes()).hexdigest()
 manifest.write_text(json.dumps(data,indent=2)+'\n')
print('Setuptools compatibility constraint saved.')
PY
printf '%s\n' 'Repairing only setuptools; the environment and other installed packages are retained.'
"$selected_python" -E -s -m pip install --no-deps --force-reinstall 'setuptools==80.9.0'
"$selected_python" -E -s -c 'import pkg_resources, obspy, importlib.metadata as m; print("Setuptools:",m.version("setuptools"));print("ObsPy:",obspy.__version__);print("pkg_resources and ObsPy import passed.")'
# Keep a complete log and bind the interpreter only after the original verification passes.
"$selected_python" -E -s - "$package_dir" <<'PY'
from pathlib import Path
import json,sys,time,traceback
root=Path(sys.argv[1]);sys.path[:0]=[str(root),str(root/'launcher')]
import environment
report_dir=root/'test-results/pkg-resources-repair';report_dir.mkdir(parents=True,exist_ok=True)
report={'python':sys.executable,'passed':False,'started':time.time()}
try:
 folder=environment.verification_folder(sys.executable)
 report['verification_report']=str(folder/'report.json')
 print('Verification report: '+str(folder/'report.json'),flush=True)
 with (report_dir/'verification.log').open('w') as log:
  def emit(line):print(line,flush=True);log.write(line+'\n');log.flush()
  data=environment.verify_and_bind(sys.executable,emit=emit)
 if not data.get('verification',{}).get('passed'):raise RuntimeError('Verification did not pass.')
 (root/'launcher/online_python.txt').write_text(sys.executable+'\n')
 report['passed']=True
except Exception:
 report['error']=traceback.format_exc();print(report['error'],file=sys.stderr)
 if report.get('verification_report'):
  try:
   detail=json.loads(Path(report['verification_report']).read_text());report['verification']=detail
   for name,error in detail.get('errors',{}).items():print(name+':\n'+error,file=sys.stderr)
  except (OSError,ValueError):pass
finally:
 report['finished']=time.time();(report_dir/'report.json').write_text(json.dumps(report,indent=2)+'\n')
raise SystemExit(0 if report['passed'] else 1)
PY
printf '\nRepair and verification passed. Start the interface with:\n  bash start_terminal.sh\n'
