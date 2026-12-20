#!/usr/bin/env bash
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
interface="${1:-terminal}"
shift
setup_requested=false
if [[ "${1:-}" == '--setup' ]]; then
 shift
 setup_requested=true
 # Explicit installation options retain the scripted setup entry.
 if [[ $# -gt 0 ]]; then exec bash "$package_dir/setup_online.sh" "$@"; fi
fi
selected_python="${PYQUAKELOC_PYTHON:-}"
if [[ -z "$selected_python" && -r "$package_dir/launcher/online_python.txt" ]]; then
 IFS= read -r selected_python < "$package_dir/launcher/online_python.txt" || true
fi
if [[ -x "$selected_python" ]] && ! "$selected_python" -I "$package_dir/launcher/online_components.py" --check >/dev/null 2>&1; then
 bash "$package_dir/setup_online.sh" --python "$selected_python" --reuse
fi
if [[ "$interface" == gui && "$(uname -s)" == Linux && "${1:-}" != --runtime-info ]]; then
 if [[ "$setup_requested" == true || ! -x "$selected_python" ]] ||
    ! "$selected_python" -I -c 'import sys; assert sys.version_info[:2] == (3,12); from PyQt5 import QtWidgets; from ruamel.yaml import YAML' >/dev/null 2>&1; then
  if ! command -v zenity >/dev/null 2>&1 && [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" && ! -t 0 ]]; then
   for chooser_python in "$selected_python" "$(command -v python3 || true)"; do
    if [[ -x "$chooser_python" ]] &&
       "$chooser_python" -I -c 'from PyQt5 import QtWidgets; import packaging' >/dev/null 2>&1; then
     exec "$chooser_python" -E -s "$package_dir/launcher/bootstrap.py" --setup
    fi
   done
  fi
  if [[ "${1:-}" == --in-place ]]; then shift; fi
  exec bash "$package_dir/launcher/linux_setup.sh" "$@"
 fi
fi
if [[ -z "$selected_python" && "$setup_requested" == true ]]; then
 printf '%s\n' 'No saved Python is available for the environment interface. Select an existing interpreter or run setup_online.sh first.' >&2
 exit 2
fi
if [[ -z "$selected_python" ]]; then
 printf '%s\n' 'First start: preparing a native Python environment online.'
 bash "$package_dir/setup_online.sh"
 IFS= read -r selected_python < "$package_dir/launcher/online_python.txt" || true
fi
if [[ ! -x "$selected_python" ]]; then
 printf 'Selected Python is unavailable: %s\n' "$selected_python" >&2
 printf '%s\n' 'Run bash setup_online.sh --python /path/to/environment/bin/python or --env /new/folder.' >&2
 exit 126
fi
unset PYTHONHOME PYTHONPATH
cd -- "$package_dir"
if [[ "$setup_requested" == true ]]; then
 if [[ "$interface" == terminal ]]; then
  exec "$selected_python" -E -s "$package_dir/launcher/bootstrap.py" --terminal --setup
 else
  exec "$selected_python" -E -s "$package_dir/launcher/bootstrap.py" --setup
 fi
fi
if [[ "${1:-}" == '--runtime-info' ]]; then
 exec "$selected_python" -E -s -c 'import json,sys,platform;print(json.dumps({"python":sys.executable,"system":platform.system(),"architecture":platform.machine(),"version":list(sys.version_info[:3])}))'
fi
if [[ "${1:-}" == '--in-place' ]]; then shift; fi
case "$interface" in
 terminal) exec "$selected_python" -E -s -u -m pyquakeloc interactive --config "$package_dir/config/basic.yaml" "$@" ;;
 gui) exec "$selected_python" -I "$package_dir/launcher/app.py" --package "$package_dir" "$@" ;;
 *) printf 'Unknown interface: %s\n' "$interface" >&2; exit 2 ;;
esac
