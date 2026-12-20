#!/usr/bin/env bash
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$package_dir/launcher/setup_progress.sh"
platform_os="$(uname -s)"
platform_arch="$(uname -m)"
case "$platform_os:$platform_arch" in
 Linux:x86_64|Linux:amd64) platform_subdir=linux-64 ;;
 Linux:aarch64|Linux:arm64) platform_subdir=linux-aarch64 ;;
 Darwin:arm64|Darwin:aarch64) platform_subdir=osx-arm64 ;;
 Darwin:x86_64) platform_subdir=osx-64 ;;
 *) printf 'Unsupported system: %s / %s\n' "$platform_os" "$platform_arch" >&2; exit 2 ;;
esac
mode=new
selected_python=''
verify_only=false
python_only=false
bootstrap_source=auto
python_channel=official
pip_index_url=''
source_selected=false
export PYQUAKELOC_SOURCE_TIMEOUT=180
environment_dir="${XDG_DATA_HOME:-$HOME/.local/share}/pyquakeloc/envs/v1.0-$platform_subdir"
report_dir="$package_dir/test-results/online-install"
while [[ $# -gt 0 ]]; do
 case "$1" in
  --pip-index-url) [[ $# -ge 2 ]] || exit 2; pip_index_url="$2"; shift 2 ;;
  --python-channel) [[ $# -ge 2 ]] || exit 2; python_channel="$2"; source_selected=true; shift 2 ;;
  --source-timeout) [[ $# -ge 2 ]] || exit 2; PYQUAKELOC_SOURCE_TIMEOUT="$2"; shift 2 ;;
  --bootstrap-source) [[ $# -ge 2 ]] || exit 2; bootstrap_source="$2"; shift 2 ;;
  --env) [[ $# -ge 2 ]] || exit 2; environment_dir="$2"; mode=new; shift 2 ;;
  --python) [[ $# -ge 2 ]] || exit 2; selected_python="$2"; mode=existing; shift 2 ;;
  --report) [[ $# -ge 2 ]] || exit 2; report_dir="$2"; shift 2 ;;
  --python-only) python_only=true; shift ;;
  --reuse) export PQL_PREPARE_RESOURCES=1; verify_only=true; shift ;;
  --verify-only) export PQL_PREPARE_RESOURCES=0; verify_only=true; shift ;;
  --detect-only) printf '%s\n' "$platform_subdir"; exit 0 ;;
  --help) printf '%s\n' 'bash setup_online.sh [--env /new/environment] [--python /existing/bin/python] [--report /output]' '--reuse prepares project resources without changing Python packages. --verify-only checks existing files offline.' 'New environments include Python 3.12. Existing environments must use Python 3.12.' 'Bootstrap source: --bootstrap-source auto|conda-forge|github' 'Python channel: --python-channel auto|official|tuna|https://channel/url' 'Package index: --pip-index-url https://host/simple (tuna channel selects TUNA PyPI unless overridden)' 'Source preparation timeout: --source-timeout SECONDS (default 180; before installation only)'; exit 0 ;;
  *) printf 'Unknown argument: %s\n' "$1" >&2; exit 2 ;;
 esac
done
[[ "$PYQUAKELOC_SOURCE_TIMEOUT" =~ ^[1-9][0-9]*$ ]] || { printf '%s\n' 'Source timeout must be a positive number of seconds.' >&2;exit 2; }
case "$python_channel" in auto|official|tuna|https://*|http://*) ;; *) printf '%s\n' 'Choose Python channel auto, official, tuna or an HTTP(S) channel URL.' >&2;exit 2 ;; esac
# Only a human starting a new environment receives a menu; scripted use stays noninteractive.
if [[ "$source_selected" == false && -z "$pip_index_url" && "$verify_only" == false && -t 0 && -t 1 && "$mode" == new && ! -x "$environment_dir/bin/python" ]]; then
 printf '%s\n' 'Download sources:' '  1. Official (conda-forge + PyPI; default)' '  2. Tsinghua mirror (conda-forge + PyPI)' '  3. Custom URLs'
 read -r -p 'Choose [1]: ' source_choice
 case "${source_choice:-1}" in
  1) python_channel=official ;;
  2) python_channel=tuna ;;
  3) read -r -p 'Python conda-forge channel URL: ' python_channel
     read -r -p 'pip package index URL (ending /simple): ' pip_index_url
     [[ -n "$python_channel" && -n "$pip_index_url" ]] || { printf '%s\n' 'Enter both source URLs.' >&2;exit 2; } ;;
  *) printf '%s\n' 'Choose 1, 2 or 3.' >&2;exit 2 ;;
 esac
fi
if [[ -z "$pip_index_url" && "$python_channel" == tuna ]]; then
 pip_index_url='https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple'
elif [[ -z "$pip_index_url" ]]; then
 pip_index_url='https://pypi.org/simple'
fi
pip_source_args=()
if [[ -n "$pip_index_url" ]]; then
 case "$pip_index_url" in https://*|http://*) ;; *) printf '%s\n' 'The pip index must be an HTTP(S) URL.' >&2;exit 2 ;; esac
 pip_source_args=(--index-url "$pip_index_url")
 printf 'Python package index: %s\n' "$pip_index_url"
fi
mkdir -p "$report_dir"
case "$bootstrap_source" in auto|conda-forge|github) ;; *) printf '%s\n' 'Choose bootstrap source auto, conda-forge or github.' >&2; exit 2 ;; esac
printf 'System: %s / %s (%s)\n' "$platform_os" "$platform_arch" "$platform_subdir"
if [[ "$mode" == new ]]; then
 [[ "$environment_dir" = /* ]] || environment_dir="$PWD/$environment_dir"
 if [[ -d "$environment_dir" && -n "$(ls -A "$environment_dir")" && ! -f "$environment_dir/.pyquakeloc-online" && ! -x "$environment_dir/bin/python" && ! -d "$environment_dir/conda-meta" ]]; then
  printf '%s\n' 'Choose an empty folder, or use --python to select its existing Python.' >&2; exit 2
 fi
 if [[ -x "$environment_dir/bin/python" ]]; then
  if "$environment_dir/bin/python" -E -s -c 'import sys;raise SystemExit(0 if sys.version_info[:2]==(3,12) else 42)'; then :
  else
   python_status=$?
   if [[ "$python_status" == 42 ]]; then
    printf '%s\n' 'The selected folder contains another Python version. Choose a new folder; existing Python is not replaced.' >&2
    exit 2
   fi
  fi
 fi
 native_packages=('python=3.12' pip)
 need_qt=false
 if [[ "$platform_subdir" == linux-aarch64 ]]; then
  # PyPI lacks a matching PyQt5 wheel. Repair incomplete managed installs too.
  native_packages+=('pyqt=5.15')
  if [[ -f "$environment_dir/.pyquakeloc-online" && -d "$environment_dir/conda-meta" ]] &&
     ! "$environment_dir/bin/python" -I -c 'from PyQt5 import QtWidgets' 2>/dev/null; then
   need_qt=true
  fi
 fi
 if [[ "$need_qt" == false && -x "$environment_dir/bin/python" ]] && "$environment_dir/bin/python" -E -s -c 'import sys;raise SystemExit(0 if sys.version_info[:2]==(3,12) else 1)'; then
  printf 'Reusing installed environment: %s\n' "$environment_dir"
  selected_python="$environment_dir/bin/python"
 elif [[ "$verify_only" == true ]]; then
  printf '%s\n' 'No installed environment found. Use --python to select an existing Python.' >&2
  exit 2
 else
 cache_dir="${XDG_CACHE_HOME:-$HOME/.cache}/pyquakeloc/online-bootstrap/$platform_subdir"
 mkdir -p "$cache_dir"
 micromamba="$cache_dir/micromamba"
 if [[ ! -x "$micromamba" ]]; then
  temporary_dir="$(mktemp -d)"
  trap 'rm -rf -- "$temporary_dir"' EXIT
  download_bootstrap() {
   printf 'Downloading from: %s\n' "$1"
   if command -v curl >/dev/null 2>&1; then
    install_run "[1/5] Manager" download "$report_dir/manager-download.log" "$2" curl --fail --location --connect-timeout 10 --max-time 90 --speed-limit 1024 --speed-time 20 --retry 0 "$1" -o "$2"
   elif command -v wget >/dev/null 2>&1; then
    install_run "[1/5] Manager" download "$report_dir/manager-download.log" "$2" wget --https-only --timeout=20 --dns-timeout=10 --connect-timeout=10 --read-timeout=20 --tries=1 "$1" -O "$2"
   else
    printf '%s\n' 'curl or wget is required to download Python.' >&2
    return 2
   fi
  }
  try_binary() {
   download_bootstrap "https://github.com/mamba-org/micromamba-releases/releases/latest/download/micromamba-$platform_subdir" "$temporary_dir/micromamba" || return 1
   chmod u+x "$temporary_dir/micromamba" || return 1
   "$temporary_dir/micromamba" --version || return 1
  }
  try_archive() {
   if ! command -v tar >/dev/null 2>&1; then
    printf '%s\n' 'Archive source skipped: no tar is available.' >&2
    return 1
   fi
   # macOS system tar handles this official archive. Linux can still use
   # the standalone binary without tar or bzip2.
   if [[ "$platform_os" == Linux ]] && ! command -v bzip2 >/dev/null 2>&1; then
    case "$(tar --version 2>/dev/null)" in
     *bsdtar*|*libarchive*) ;;
     *) printf '%s\n' 'Archive source skipped: bzip2 support is unavailable; use the standalone source.' >&2;return 1 ;;
    esac
   fi
   download_bootstrap "https://micro.mamba.pm/api/micromamba/$platform_subdir/latest" "$temporary_dir/micromamba.tar.bz2" || return 1
   tar -xjf "$temporary_dir/micromamba.tar.bz2" -C "$temporary_dir" bin/micromamba || return 1
   chmod u+x "$temporary_dir/bin/micromamba" || return 1
   "$temporary_dir/bin/micromamba" --version || return 1
   mv "$temporary_dir/bin/micromamba" "$temporary_dir/micromamba" || return 1
  }
  printf 'Preparing native environment manager: %s\n' "$platform_subdir"
  downloaded=false
  if [[ "$bootstrap_source" == conda-forge ]]; then
   if try_archive; then downloaded=true; fi
  elif [[ "$bootstrap_source" == github ]]; then
   if try_binary; then downloaded=true; fi
  elif [[ "$platform_os" == Darwin ]]; then
   if try_archive; then downloaded=true
   else
    printf '%s\n' 'Official archive unavailable. Trying the official standalone source.'
    if try_binary; then downloaded=true; fi
   fi
  else
   if try_binary; then downloaded=true
   else
    printf '%s\n' 'Standalone download unavailable. Trying the official archive source.'
    if try_archive; then downloaded=true; fi
   fi
  fi
  if [[ "$downloaded" != true ]]; then
   printf '%s\n' 'No usable environment manager was downloaded. No environment was created.' \
    'Check access to the download hosts or proxy settings, then retry.' >&2
   exit 2
  fi
  mv "$temporary_dir/micromamba" "$micromamba"
 else
  printf 'Using cached native environment manager: %s\n' "$micromamba"
 fi
 printf 'Preparing Python 3.12 in: %s\n' "$environment_dir"
 official_channel='https://conda.anaconda.org/conda-forge'
 mirror_channel='https://mirrors.tuna.tsinghua.edu.cn/anaconda/cloud/conda-forge'
 case "$python_channel" in
  auto|official) active_channel="$official_channel" ;;
  tuna) active_channel="$mirror_channel" ;;
  *) active_channel="$python_channel" ;;
 esac
 attempt=1
 while true; do
  action=create
  if [[ -d "$environment_dir/conda-meta" ]]; then action=install;fi
  printf 'Python source: %s\n' "$active_channel"
  if MAMBA_REMOTE_CONNECT_TIMEOUT_SECS=10 MAMBA_REMOTE_MAX_RETRIES=1 MAMBA_REMOTE_BACKOFF_FACTOR=1 MAMBA_USE_SHARDED_REPODATA=false MAMBA_REPODATA_USE_ZST=true install_run "[2/5] Python" python "$report_dir/python-source-$attempt.log" '' "$micromamba" --root-prefix "$cache_dir/root" "$action" --yes --prefix "$environment_dir" --override-channels --channel "$active_channel" --log-level info "${native_packages[@]}"; then
   break
  else
   status=$?
   if [[ "$python_channel" == auto && "$attempt" == 1 && "$INSTALL_TRANSACTION_STARTED" == false ]]; then
    printf '%s\n' 'Official source preparation failed or timed out before installation. Trying the Tsinghua conda-forge mirror.'
    active_channel="$mirror_channel";attempt=2
   else
    printf 'Python setup stopped. Cached downloads and the selected folder were retained. See %s\n' "$report_dir/python-source-$attempt.log" >&2
    exit "$status"
   fi
  fi
 done
 printf 'PyQuakeLoc online environment: %s\n' "$platform_subdir" > "$environment_dir/.pyquakeloc-online"
 selected_python="$environment_dir/bin/python"
 fi
fi
if [[ "$python_only" == true ]]; then
 printf 'Native Python prepared: %s\n' "$selected_python"
 exit 0
fi
[[ -x "$selected_python" ]] || { printf 'Python is not executable: %s\n' "$selected_python" >&2; exit 2; }
# Use the selected native Python, never launcher/runtime's Linux executable.
if [[ "$verify_only" == true ]]; then
 "$selected_python" -E -s "$package_dir/ci/install_online.py" ${pip_source_args[@]+"${pip_source_args[@]}"} --report "$report_dir" --verify-only
else
 "$selected_python" -E -s "$package_dir/ci/install_online.py" ${pip_source_args[@]+"${pip_source_args[@]}"} --report "$report_dir"
fi
printf '\nReady. Start the terminal interface with:\n  "%s" -E -s -u -m pyquakeloc interactive --config "%s/config/basic.yaml"\n' "$selected_python" "$package_dir"
printf 'Run the command from this program folder.\n'
