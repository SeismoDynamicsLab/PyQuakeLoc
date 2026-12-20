#!/usr/bin/env bash
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ "$(uname -s)" == Darwin ]]; then
 exec /bin/bash "$package_dir/Start-PyQuakeLoc.command" "$@"
fi
exec bash "$package_dir/launcher/start_online.sh" gui "$@"
