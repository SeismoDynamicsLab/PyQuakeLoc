#!/usr/bin/env bash
# Progress before Python exists: one terminal status line, complete command logs.
install_progress_start=$SECONDS
export PYQUAKELOC_INSTALL_START_EPOCH="$(date +%s)"
install_progress_phase() {
 local kind="$1" recent="$2" previous="$3"
 if [[ "$kind" != python ]]; then printf '%s' "$previous";return;fi
 case "$recent" in
  *'Transaction finished'*) printf '%s' 'Finishing' ;;
  *'Linking '*|*'Unlinking '*|*'Transaction starting'*) printf '%s' 'Installing packages' ;;
  *'repodata'*|*'metadata'*) printf '%s' 'Source metadata' ;;
  *'Solving environment'*|*'Resolving'*|*'libsolv'*) printf '%s' 'Resolving dependencies' ;;
  *'Downloading'*|*'Extracting'*) printf '%s' 'Downloading / extracting' ;;
  *) printf '%s' "$previous" ;;
 esac
}
install_run() {
 local label="$1" kind="$2" log="$3" data_file="$4"
 shift 4
 mkdir -p "${log%/*}"
 if [[ -s "$log" ]]; then mv -f "$log" "$log.previous";fi
 printf '\n=== %s | %s ===\n' "$(date -u '+%Y-%m-%d %H:%M:%S UTC')" "$label" >> "$log"
 printf 'Installation step: %s\nLog: %s\n' "$label" "$log"
 local started=$SECONDS last_activity=$SECONDS last_print=-30 previous_size=-1 current_size=0
 local source_timeout
 local phase='Starting' old_phase='' message='' idle=0 bytes='' child_pid status=0 interrupted=false timed_out=false warned=false
 INSTALL_TRANSACTION_STARTED=false
 if [[ "$kind" == download ]]; then phase='Downloading';fi
 "$@" >> "$log" 2>&1 &
 child_pid=$!
 trap 'interrupted=true; kill -TERM "$child_pid" 2>/dev/null || true' INT TERM
 while kill -0 "$child_pid" 2>/dev/null; do
  current_size=$(wc -c < "$log")
  if [[ "$current_size" != "$previous_size" ]]; then
   previous_size="$current_size";last_activity=$SECONDS
   case "$(tail -n 15 "$log")" in *'Transaction starting'*|*'Linking '*) INSTALL_TRANSACTION_STARTED=true ;; esac
   phase="$(install_progress_phase "$kind" "$(tail -n 6 "$log")" "$phase")"
  fi
  idle=$((SECONDS-last_activity));bytes=''
  if [[ -n "$data_file" && -f "$data_file" ]]; then
   current_size=$(wc -c < "$data_file")
   bytes=" | received $((current_size/1024)) KiB"
  fi
  message="$label: $phase | step $((SECONDS-started))s | idle ${idle}s | total $((SECONDS-install_progress_start))s$bytes"
  if [[ "$idle" -ge 30 && "$warned" == false ]]; then
   if [[ -t 1 && "${TERM:-}" != dumb ]]; then printf '\r\033[2K';fi
   printf 'Waiting: no new installer output for %ss. Log: %s\n' "$idle" "$log"
   warned=true
  elif [[ "$idle" -lt 30 ]]; then warned=false;fi
  if [[ -t 1 && "${TERM:-}" != dumb ]]; then
   local columns="${COLUMNS:-100}"
   [[ "$columns" =~ ^[0-9]+$ ]] || columns=100
   [[ "$columns" -gt 20 ]] || columns=100
   printf '\r\033[2K%s' "${message:0:$((columns-1))}"
  elif [[ "$phase" != "$old_phase" || $((SECONDS-last_print)) -ge 15 ]]; then
   printf '[INSTALL] %s\n' "$message";last_print=$SECONDS;old_phase="$phase"
  fi
  if [[ "$kind" == python && "$INSTALL_TRANSACTION_STARTED" == false ]]; then
   source_timeout="${PYQUAKELOC_SOURCE_TIMEOUT:-180}"
   if [[ "$idle" -ge "$source_timeout" ||
         ( "$phase" != 'Downloading / extracting' && $((SECONDS-started)) -ge "$source_timeout" ) ]]; then
    timed_out=true
    printf '\nSource preparation exceeded %ss; stopping this attempt.\n' "$source_timeout" >> "$log"
    kill -TERM "$child_pid" 2>/dev/null || true
    break
   fi
  fi
  if [[ "$interrupted" == true ]]; then break;fi
  sleep 1
 done
 if [[ "$interrupted" == true || "$timed_out" == true ]]; then
  sleep 2
  if kill -0 "$child_pid" 2>/dev/null; then kill -KILL "$child_pid" 2>/dev/null || true;fi
 fi
 if wait "$child_pid"; then status=0;else status=$?;fi
 trap - INT TERM
 if [[ -t 1 && "${TERM:-}" != dumb ]]; then printf '\r\033[2K';fi
 if [[ "$interrupted" == true ]]; then
  printf 'Stopped: %s. Log: %s\n' "$label" "$log" >&2
  exit 130
 fi
 case "$(cat "$log")" in *'Transaction starting'*|*'Linking '*) INSTALL_TRANSACTION_STARTED=true ;; esac
 if [[ "$timed_out" == true ]]; then status=75;fi
 if [[ "$status" -ne 0 ]]; then
  printf 'FAILED: %s (exit %s). Log: %s\n' "$label" "$status" "$log" >&2
  tail -n 15 "$log" >&2
  return "$status"
 fi
 printf 'Completed: %s | %ss\n' "$label" "$((SECONDS-started))"
}
