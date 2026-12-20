#!/usr/bin/env bash
# First-start Linux chooser. Zenity is optional when launched from a terminal.
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
title='PyQuakeLoc 1.0'
graphical=false
if [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]] && command -v zenity >/dev/null 2>&1; then
 graphical=true
elif [[ ! -t 0 ]]; then
 printf '%s\n' 'Open bash start_launcher.sh in a terminal to choose an environment. Install Zenity to open the chooser from a Linux desktop shortcut.' >&2
 exit 2
fi

choose() {
 local prompt="$1" answer option
 shift
 if [[ "$graphical" == true ]]; then
  zenity --list --title="$title" --text="$prompt" --width=570 --height=300 --column=Choice "$@"
 else
  printf '%s\n' "$prompt" >&2
  local i=1
  for option in "$@"; do printf '  %d. %s\n' "$i" "$option" >&2; ((i+=1)); done
  read -r -p 'Choose a number (Enter selects 1, q cancels): ' answer || return 1
  answer="${answer:-1}"
  [[ "$answer" =~ ^[1-9]$ ]] && ((answer <= $#)) || return 1
  printf '%s\n' "${!answer}"
 fi
}

ask_text() {
 local prompt="$1" default="$2" answer
 if [[ "$graphical" == true ]]; then
  zenity --entry --title="$title" --text="$prompt" --entry-text="$default" --width=570
 else
  read -r -p "$prompt${default:+ [$default]}: " answer || return 1
  printf '%s\n' "${answer:-$default}"
 fi
}

choose_folder() {
 local prompt="$1" folder
 if [[ "$graphical" == true ]]; then
  zenity --file-selection --directory --title="$prompt" --filename="$HOME/"
 else
  read -r -p "$prompt: " folder || return 1
  printf '%s\n' "${folder/#\~/$HOME}"
 fi
}
show_message() {
 local type="$1" message="$2"
 if [[ "$graphical" == true ]]; then
  zenity "--$type" --title="$title" --text="$message" --no-markup --width=570
 else
  printf '%s\n' "$message" >&2
 fi
}
fail() { show_message error "$1" || true; exit 2; }

existing='Use an existing Python environment'
create='Create a complete environment'
repair='Repair an existing environment'
choice="$(choose 'How would you like to prepare PyQuakeLoc?' "$existing" "$create" "$repair")" || exit 0
case "$choice" in
 "$create")
  parent="$(choose_folder 'Choose the parent folder for the new environment')" || exit 0
  name="$(ask_text 'New environment folder name' 'PyQuakeLoc-env')" || exit 0
  case "$name" in ''|.|..|*/*|*$'\n'*|*$'\r'*) fail 'Enter a single folder name.' ;; esac
  [[ -d "$parent" ]] || fail 'Choose an existing parent folder.'
  parent="$(cd -- "$parent" && pwd)" || fail "Cannot open the selected parent folder."
  target="${parent%/}/$name"
  options=(--env "$target")
  ;;
 "$existing"|"$repair")
  folder="$(choose_folder 'Choose an existing Python 3.12 environment folder')" || exit 0
  folder="$(cd -- "$folder" && pwd)" || fail "Cannot open the selected environment folder."
  target="${folder%/}/bin/python"
  [[ -x "$target" ]] || fail "No executable bin/python in the selected folder."
  options=(--python "$target")
  ;;
 *) exit 0 ;;
esac

if [[ "$choice" == "$existing" ]]; then
 options+=(--reuse)
 message='Download missing project resources, verify the environment and launch PyQuakeLoc.'
else
 automatic='Official first (Tsinghua fallback for Python)'
 official='Official (conda-forge and PyPI)'
 mirror='Tsinghua mirror'
 custom='Custom URLs'
 source="$(choose 'Choose the download sources.' "$automatic" "$official" "$mirror" "$custom")" || exit 0
 index='https://pypi.org/simple'
 case "$source" in
  "$automatic") channel=auto ;;
  "$official") channel=official ;;
  "$mirror") channel=tuna; index='https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple' ;;
  "$custom")
   channel="$(ask_text 'Python conda-forge channel URL' 'https://conda.anaconda.org/conda-forge')" || exit 0
   index="$(ask_text 'pip package index URL (ending in /simple)' 'https://pypi.org/simple')" || exit 0
   case "$channel" in https://*|http://*) ;; *) fail 'Enter an HTTP(S) Python channel URL.' ;; esac
   case "$index" in https://*|http://*) ;; *) fail 'Enter an HTTP(S) package index URL.' ;; esac
   ;;
  *) exit 0 ;;
 esac
 options+=(--python-channel "$channel" --pip-index-url "$index")
 message='Install the required dependencies and launch PyQuakeLoc after verification.'
fi

printf -v explanation '%s\n\n%s' "$message" "$target"
if [[ "$graphical" == true ]]; then
 zenity --question --title="$title" --text="$explanation" --no-markup --width=570 --ok-label=Continue --default-cancel || exit 0
else
 printf '%s\n' "$explanation"
 read -r -p 'Continue [y/N]? ' confirm || exit 0
 [[ "$confirm" == [yY] || "$confirm" == [yY][eE][sS] ]] || exit 0
fi

cd -- "$package_dir"
if [[ "$graphical" == true ]]; then
 log_dir="$package_dir/test-results/online-install"
 mkdir -p -- "$log_dir"
 log="$(mktemp "$log_dir/linux-launcher-XXXXXX.log")"
 (
  bash "$package_dir/setup_online.sh" "${options[@]}" &&
   printf '%s\n' 'Launcher environment setup completed.'
 ) > "$log" 2>&1 &
 installer=$!
 # Zenity's percentage reflects completed stage boundaries, not download bytes.
 default_step=1
 skipped=''
 if [[ "$choice" != "$create" ]]; then
  default_step=3
  skipped=' | Steps 1–2 skipped'
 fi
 stage_names=('Environment manager' 'Python 3.12' 'Dependencies' 'Verification' 'Save interpreter')
 started=$SECONDS
 coproc PQL_PROGRESS {
  exec zenity --progress --title="$title — Environment preparation" --text='Preparing the installer…' --no-cancel --auto-close --width=650
 }
 progress_pid=$!
 progress_input="${PQL_PROGRESS[1]:-}"
 progress_fd=''
 if [[ -n "$progress_input" ]]; then
  { exec {progress_fd}>&"$progress_input"; } 2>/dev/null || progress_fd=''
  exec {progress_input}>&-
 fi
 # The progress writer runs independently so a blocked dialog cannot hold up launch.
 if [[ -n "$progress_fd" ]]; then
  (
   trap '' PIPE
   while true; do
    IFS='|' read -r step detail < <(awk -v step="$default_step" '
     /^Preparing Python 3[.]12 in:/ && step < 2 { step = 2; detail = "" }
     /^Installation step: \[[1-4]\/5\]/ || /^\[INSTALL\] \[[1-4]\/5\]/ {
      line = $0
      sub(/^[^[]*(\[INSTALL\] )?/, "", line)
      step = substr(line, 2, 1) + 0
      sub(/^\[[1-4]\/5\] /, "", line)
      sub(/ \|.*/, "", line)
      sub(/^(Manager|Python|Dependencies|Verification)(: |$)/, "", line)
      gsub(/[<>&]/, " ", line)
      detail = substr(line, 1, 100)
      if (step == 2 && match($0, /idle [0-9]+s/)) {
       idle = substr($0, RSTART+5, RLENGTH-6) + 0
       if (idle >= 30) detail = detail " (no new output for " idle " s)"
      }
     }
     /^Official source preparation failed or timed out/ { step = 2; detail = "Switching to the Tsinghua mirror" }
     /^Waiting: no new installer output for / {
      if (step == 2) detail = detail " (waiting for installer output)"
     }
     /^\[5\/5\] Verified interpreter saved[.]/ { step = 5; detail = "" }
     /^Launcher environment setup completed[.]$/ { step = 6; detail = "" }
     END { print step "|" detail }
    ' "$log")
    if ((step == 6)); then
     printf '# 5/5 Environment ready\n100\n'
     exit
    fi
    suffix=''
    if [[ -n "$detail" ]]; then suffix=" — $detail"; fi
    message="$step/5 ${stage_names[step-1]}$suffix | $((SECONDS-started)) s elapsed$skipped"
    printf '%s\n# %s\n' "$(((step-1)*20))" "$message" || exit 0
    sleep 1
   done
  ) 2>/dev/null >&"$progress_fd" &
  progress_writer=$!
  exec {progress_fd}>&-
 fi

 installed=false
 if wait "$installer"; then
  installed=true
  # Give the progress dialog a bounded interval to display completion and close.
  for _ in 1 2 3; do
   kill -0 "$progress_pid" 2>/dev/null || break
   sleep 0.4
  done
 fi
 if [[ -n "$progress_fd" ]]; then kill "$progress_writer" 2>/dev/null || true; fi
 kill "$progress_pid" 2>/dev/null || true
 if [[ "$installed" == false ]]; then
  python_failure="$(awk '/^FAILED: \[2\/5\] Python/ { failure = $0 } END { print failure }' "$log")"
  if [[ -n "$python_failure" ]]; then
   printf -v error 'Python installation failed at step 2/5. You can retry with a different Python source or select the environment you already installed.\n\n%s\n\nLauncher log: %s' "$python_failure" "$log"
  else
   printf -v error 'Environment setup failed. You can reopen the chooser and try another environment or source.\n\nLog: %s' "$log"
  fi
  show_message error "$error" || true
  exit 1
 fi
else
 bash "$package_dir/setup_online.sh" "${options[@]}"
fi
python=''
if [[ -r "$package_dir/launcher/online_python.txt" ]]; then
 IFS= read -r python < "$package_dir/launcher/online_python.txt" || true
fi
[[ -x "$python" ]] || fail 'The verified Python path could not be loaded.'
unset PYTHONHOME PYTHONPATH
exec "$python" -I "$package_dir/launcher/app.py" --package "$package_dir" "$@"
