#!/usr/bin/env bash
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
printf '%s\n' 'This online test uses the current terminal. Adjust its font in terminal settings.'
exec bash "$package_dir/start_terminal.sh" "$@"
