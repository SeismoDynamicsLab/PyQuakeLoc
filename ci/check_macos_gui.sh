#!/bin/bash
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
[[ "$(uname -s)" == Darwin ]] || { printf '%s\n' 'Run this check on macOS.' >&2; exit 2; }
/usr/bin/plutil -lint "$package_dir/PyQuakeLoc.app/Contents/Info.plist"
/usr/bin/codesign --verify --strict "$package_dir/PyQuakeLoc.app"
work_dir="$(mktemp -d)"
trap 'rm -rf -- "$work_dir"' EXIT
/usr/bin/osacompile -o "$work_dir/setup.scpt" "$package_dir/launcher/macos_setup.applescript"
for entry in start_launcher.sh Start-PyQuakeLoc.command launcher/start_macos.sh launcher/macos_install_and_open.sh; do
 /bin/bash -n "$package_dir/$entry"
done
selected_python="${PYQUAKELOC_PYTHON:-}"
if [[ -z "$selected_python" && -r "$package_dir/launcher/online_python.txt" ]]; then
 IFS= read -r selected_python < "$package_dir/launcher/online_python.txt" || true
fi
[[ -x "$selected_python" ]] || { printf '%s\n' 'Choose and verify an environment first; this check does not install dependencies.' >&2; exit 2; }
"$selected_python" -I "$package_dir/launcher/macos_gui.py" --package "$package_dir" --screenshots "$package_dir/test-results/macos-gui"
printf '%s\n' 'Syntax checks and offscreen interface preview passed. Finder, dialogs, clipboard and full-workflow checks still require manual testing on macOS.'
