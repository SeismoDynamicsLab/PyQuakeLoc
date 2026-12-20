#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CONFIG="${1:?usage: run_phasenet.sh RESOLVED_CONFIG.yaml}"

eval "$(python - "$CONFIG" <<'PY'
import shlex, sys, yaml
c = yaml.safe_load(open(sys.argv[1], encoding='utf-8'))
values = {
    'START': c['region']['start_time'][:10],
    'END': c['region']['end_time'][:10],
    'SAC': c['pick']['input_dir'],
    'PICKS': c['pick']['output_dir'],
    'ENV': c['runtime']['phasenet_environment'],
    'PHASENET': c['runtime']['phasenet_dir'],
    'MODEL': c['pick']['model_dir'],
    'BATCH': str(c['pick']['batch_size']),
    'HIGHPASS': str(c['pick']['highpass_filter_hz']),
    'MIN_P_PROB': str(c['pick']['minimum_p_probability']),
    'MIN_S_PROB': str(c['pick']['minimum_s_probability']),
    'AMPLITUDE': '--amplitude' if c['pick']['save_amplitude'] else '',
    'SAC_GLOB': str(c['pick'].get('sac_glob', '*.sac')),
}
for key, value in values.items():
    print(f'{key}={shlex.quote(str(value))}')
PY
)"

day="$START"
while [[ "$day" < "$END" ]]; do
    d="${day//-/}"
    sacdir="$SAC/$d"
    if [[ ! -d "$sacdir" ]]; then
        echo "[pick] missing input directory: $sacdir" >&2
        exit 2
    fi
    outdir="$PICKS/$d"
    mkdir -p "$outdir"
    signature="engine=phasenet model=$MODEL highpass=$HIGHPASS min_p=$MIN_P_PROB min_s=$MIN_S_PROB batch=$BATCH amplitude=$AMPLITUDE glob=$SAC_GLOB"
    if [[ -s "$outdir/picks.csv" && -f "$outdir/.pick_complete" ]] \
       && [[ "$(<"$outdir/.pick_complete")" == "$signature" ]]; then
        echo "[pick] reuse completed $d"
        day="$(date -I -d "$day + 1 day")"
        continue
    fi
    flist="$outdir/fname.csv"
    { echo fname; find "$sacdir" -maxdepth 1 -type f -iname "$SAC_GLOB" -printf '%f\n' | sort; } > "$flist"
    if [[ "$(wc -l < "$flist")" -le 1 ]]; then
        echo "[pick] no SAC files in $sacdir" >&2
        exit 2
    fi
    echo "[pick] PhaseNet $d (bounded-memory chunks)"
    amplitude_args=()
    if [[ -n "$AMPLITUDE" ]]; then
        amplitude_args+=(--amplitude)
    fi
    conda run --no-capture-output -n "$ENV" \
        python "$ROOT/2_pick/run_phasenet_chunked.py" \
        --phasenet-dir "$PHASENET" --model-dir "$MODEL" \
        --data-dir "$sacdir" --data-list "$flist" --result-dir "$outdir" \
        --batch-size "$BATCH" --highpass-filter "$HIGHPASS" \
        --min-p-prob "$MIN_P_PROB" --min-s-prob "$MIN_S_PROB" \
        --chunk-hours "${SEISLOC_PICK_CHUNK_HOURS:-6}" \
        "${amplitude_args[@]}"
    printf '%s\n' "$signature" > "$outdir/.pick_complete"
    day="$(date -I -d "$day + 1 day")"
done
