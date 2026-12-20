#!/bin/bash
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
mode="${1:?Missing setup mode}"
target="${2:?Missing environment path}"
channel="${3:-official}"
index="${4:-https://pypi.org/simple}"
case "$mode" in
 verify) options=(--python "$target" --reuse) ;;
 new) options=(--env "$target" --python-channel "$channel" --pip-index-url "$index") ;;
 repair) options=(--python "$target" --python-channel "$channel" --pip-index-url "$index") ;;
 *) printf 'Unknown setup mode: %s\n' "$mode" >&2;exit 2 ;;
esac
if ! /bin/bash "$package_dir/setup_online.sh" "${options[@]}"; then
 printf '\n%s\n' 'Environment setup failed. The application was not started. Review the report and log shown above.' >&2
 exit 1
fi
exec /bin/bash "$package_dir/launcher/start_macos.sh"
