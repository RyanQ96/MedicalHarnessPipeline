#!/usr/bin/env bash
# Cold-start batch measurement for the v2 pipeline:
#   t0 = launch of the SGLang server (no model resident) -> server ready -> pipeline batch -> all exports written.
# Usage: scripts/v2_cold_batch.sh GPUS QUESTIONS_JSONL OUT_DIR [CONCURRENCY] [extra spark2.run args...]
# Example: scripts/v2_cold_batch.sh 4,5,6,7 eval/v2_dev14_questions.jsonl runs/v2-cold-dev14 16
set -eo pipefail
GPUS=$1; QS=$2; OUT=$3; CONC=${4:-16}; shift $(( $# < 4 ? $# : 4 ))
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
PORT=${PORT:-31100}
NGPU=$(echo "$GPUS" | tr ',' '\n' | wc -l)
mkdir -p "$OUT"
T0=$(date +%s.%N)
scripts/serve_v2.sh "$GPUS" "$PORT" ${MEM:-0.85} --dp-size "$NGPU" --load-balance-method total_tokens ${SERVE_EXTRA:-} > "$OUT/sglang.log" 2>&1 &
SPID=$!
trap 'kill $SPID 2>/dev/null || true' EXIT
until curl -sf "http://127.0.0.1:$PORT/health" >/dev/null 2>&1 && grep -q "fired up and ready" "$OUT/sglang.log"; do
  kill -0 $SPID 2>/dev/null || { echo "server died"; tail -30 "$OUT/sglang.log"; exit 1; }
  sleep 2
done
T_READY=$(date +%s.%N)
FIRST_GPU=$(echo "$GPUS" | cut -d, -f1)
SPARK2_RERANK_DEVICE=cuda:0 CUDA_VISIBLE_DEVICES=$FIRST_GPU .venv/bin/python -m spark2.run --questions "$QS" --out "$OUT" \
  --llm-url "http://127.0.0.1:$PORT/v1" --concurrency "$CONC" "$@" 2>&1 | grep -v -E "Warning|Loading weights" | tee "$OUT/run.log"
T_END=$(date +%s.%N)
NQ=$(grep -c . "$QS")
NVALID=$(grep -c . "$OUT/answers.jsonl" || true)
python3 - "$T0" "$T_READY" "$T_END" "$NQ" "$NVALID" "$GPUS" "$OUT" <<'EOF'
import json, sys
t0, tr, te, nq, nv, gpus, out = float(sys.argv[1]), float(sys.argv[2]), float(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), sys.argv[6], sys.argv[7]
s = json.load(open(f"{out}/summary.json"))
rep = dict(gpus=gpus, n_gpus=len(gpus.split(",")), questions=nq, valid_exports=nv,
           server_cold_start_s=round(tr - t0, 1), batch_wall_s=round(te - tr, 1), cold_to_all_exports_s=round(te - t0, 1),
           amortized_cold_s_per_question=round((te - t0) / max(1, nq), 1),
           amortized_warm_s_per_question=round((te - tr) / max(1, nq), 1),
           gpu_hours_cold_to_exports=round((te - t0) * len(gpus.split(",")) / 3600, 3),
           latency_mean_s=s.get("latency_mean_s"), latency_max_s=max(s.get("latency_s", {0: 0}).values()),
           failures=s.get("failures"), usage={k: v for k, v in s.get("usage", {}).items() if k != "by_stage"})
json.dump(rep, open(f"{out}/cold_batch.json", "w"), indent=1)
print(json.dumps(rep, indent=1))
EOF
