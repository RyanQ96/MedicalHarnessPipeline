#!/usr/bin/env bash
# Serve Qwen3.5-35B-A3B (FP8 by default) with SGLang on one or more GPUs.
# Usage: scripts/serve_v2.sh GPU_LIST PORT [MEM_FRACTION] [extra sglang args...]
set -eo pipefail
GPUS=${1:-4}; PORT=${2:-31000}; MEM=${3:-0.85}; shift $(( $# < 3 ? $# : 3 ))
MODEL=${MODEL:-$HOME/models/Qwen3.5-35B-A3B-FP8}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
export CUDA_HOME=/usr/local/cuda-13.0
export PATH="$ROOT/.venv/bin:$CUDA_HOME/bin:$PATH"
export CUDA_VISIBLE_DEVICES=$GPUS
export SGLANG_ENABLE_JIT_DEEPGEMM=${SGLANG_ENABLE_JIT_DEEPGEMM:-0}
exec "$ROOT/.venv/bin/python" -m sglang.launch_server \
  --model-path "$MODEL" --served-model-name qwen \
  --host 127.0.0.1 --port "$PORT" --mem-fraction-static "$MEM" \
  --context-length 65536 --reasoning-parser qwen3 \
  --disable-flashinfer-autotune --constrained-json-disable-any-whitespace \
  --trust-remote-code "$@"
