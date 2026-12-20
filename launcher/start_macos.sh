#!/bin/bash
# Native desktop entry; importing the application never installs dependencies.
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ "$(uname -s)" != Darwin ]]; then
 printf '%s\n' 'This entry is for macOS. On Linux use bash start_launcher.sh.' >&2
 exit 2
fi
unset PYTHONHOME PYTHONPATH QT_PLUGIN_PATH QT_QPA_PLATFORM_PLUGIN_PATH
log_dir="$HOME/Library/Logs/PyQuakeLoc"
mkdir -p "$log_dir"
log_file="$log_dir/gui-$(date +%Y%m%d-%H%M%S)-$$.log"
if [[ "${1:-}" == --setup ]]; then
 exec /usr/bin/osascript "$package_dir/launcher/macos_setup.applescript" "$package_dir"
fi
selected_python="${PYQUAKELOC_PYTHON:-}"
if [[ -z "$selected_python" && -r "$package_dir/launcher/online_python.txt" ]]; then
 IFS= read -r selected_python < "$package_dir/launcher/online_python.txt" || true
fi
if [[ -x "$selected_python" ]] && ! "$selected_python" -I "$package_dir/launcher/online_components.py" --check >/dev/null 2>&1; then
 bash "$package_dir/setup_online.sh" --python "$selected_python" --reuse
fi
if [[ ! -x "$selected_python" ]] || ! "$selected_python" -I -c 'import sys; assert sys.version_info[:2] == (3,12); from PyQt5 import QtWidgets; from ruamel.yaml import YAML' >> "$log_file" 2>&1; then
 exec /usr/bin/osascript "$package_dir/launcher/macos_setup.applescript" "$package_dir"
fi
cd -- "$package_dir"
if "$selected_python" -I "$package_dir/launcher/macos_gui.py" --package "$package_dir" "$@" >> "$log_file" 2>&1; then
 exit 0
else
 result=$?
 /usr/bin/osascript "$package_dir/launcher/macos_setup.applescript" "$package_dir" --error "$log_file" || true
 exit "$result"
fi
