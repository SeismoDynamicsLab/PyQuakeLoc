#!/usr/bin/env bash
set -euo pipefail

if [[ "${1:-}" == --help ]]; then
    printf '%s\n' 'Usage: bash register_launcher.sh' \
        'Registers bash start_launcher.sh and bash start_terminal.sh for the current user.'
    exit 0
fi
if [[ $# -ne 0 ]]; then
    printf '%s\n' 'Usage: bash register_launcher.sh' >&2
    exit 2
fi

package_dir="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
launchers=(start_launcher.sh start_terminal.sh)
if [[ ! -f "$package_dir/pyquakeloc/__main__.py" ]]; then
    printf '%s\n' 'Run this script from an extracted PyQuakeLoc package.' >&2
    exit 2
fi
bin_dir="$HOME/.local/bin"
marker='# PyQuakeLoc registered launcher'
mkdir -p -- "$bin_dir"
for entry in "${launchers[@]}"; do
    launcher="$bin_dir/$entry"
    if [[ ! -f "$package_dir/$entry" ]]; then
        printf 'The package is missing %s. Extract the complete release.\n' "$entry" >&2
        exit 2
    fi
    if [[ -L "$launcher" ]] || { [[ -e "$launcher" ]] && { [[ ! -f "$launcher" ]] || ! grep -Fxq "$marker" "$launcher"; }; }; then
        printf 'An existing file would be replaced: %s\n' "$launcher" >&2
        exit 2
    fi
done

staged=''
trap '[[ -z "$staged" ]] || rm -f -- "$staged"' EXIT
for entry in "${launchers[@]}"; do
    launcher="$bin_dir/$entry"
    staged="$(mktemp "$bin_dir/.pyquakeloc-launcher.XXXXXX")"
    {
        printf '#!/usr/bin/env bash\n%s\n' "$marker"
        printf 'package_dir=%q\nentry=%q\n' "$package_dir" "$entry"
        cat <<'WRAPPER'
if [[ ! -f "$package_dir/$entry" ]]; then
    printf 'PyQuakeLoc package folder is unavailable: %s\n' "$package_dir" >&2
    printf '%s\n' 'Run bash register_launcher.sh from the current package folder.' >&2
    exit 2
fi
exec /bin/bash "$package_dir/$entry" "$@"
WRAPPER
    } > "$staged"
    chmod 755 "$staged"
    mv -f -- "$staged" "$launcher"
    staged=''
    printf 'Registered %s\n' "$launcher"
done

show_commands() {
    printf '%s\n' '  bash start_terminal.sh   # terminal interface' \
        '  bash start_launcher.sh   # graphical interface'
}
if [[ "$(type -P start_launcher.sh || true)" == "$bin_dir/start_launcher.sh" &&
      "$(type -P start_terminal.sh || true)" == "$bin_dir/start_terminal.sh" ]]; then
    printf '%s\n' 'From any working directory:'
    show_commands
    exit 0
fi

add_path() {
    local profile="$1"
    [[ ! -e "$profile" || -f "$profile" ]] || {
        printf 'Add %s to PATH in your shell startup settings. Cannot update %s.\n' "$bin_dir" "$profile" >&2
        return 1
    }
    if ! grep -Fxqs '# PyQuakeLoc launcher PATH' "$profile"; then
        cat >> "$profile" <<'PROFILE'

# PyQuakeLoc launcher PATH
case "$PATH" in
    "$HOME/.local/bin"|"$HOME/.local/bin:"*) ;;
    *) export PATH="$HOME/.local/bin:$PATH" ;;
esac
PROFILE
    fi
}

case "${SHELL:-/bin/bash}" in
    */zsh)
        add_path "${ZDOTDIR:-$HOME}/.zshrc"
        ;;
    */bash)
        add_path "$HOME/.bashrc"
        login="$HOME/.profile"
        if [[ -f "$HOME/.bash_profile" ]]; then
            login="$HOME/.bash_profile"
        elif [[ -f "$HOME/.bash_login" ]]; then
            login="$HOME/.bash_login"
        fi
        add_path "$login"
        ;;
    *)
        printf 'Add %s to your shell PATH for future sessions.\n' "$bin_dir"
        ;;
esac
printf '%s\n' 'Open a new terminal and run either command:'
show_commands
printf '%s\n' 'To use them in this Bash or Zsh session first run:' \
    '  export PATH="$HOME/.local/bin:$PATH"'
