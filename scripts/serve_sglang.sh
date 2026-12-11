#!/usr/bin/env bash
# Serve a model with SGLang's OpenAI-compatible API on localhost.
# Usage: [CONDA_ENV=sglang] scripts/serve_sglang.sh MODEL PORT GPU [MEM_FRACTION] [extra sglang args...]
set -eo pipefail
MODEL=${1:-Qwen/Qwen3-0.6B}
PORT=${2:-30000}
GPU=${3:-0}
MEM=${4:-0.85}
shift $(( $# < 4 ? $# : 4 ))
if [[ -n "${CONDA_ENV:-}" ]]; then
  # activation exports the nvcc/gcc toolchain that SGLang's JIT kernels link against
  eval "$(conda shell.bash hook)"
  conda activate "$CONDA_ENV"
fi
CUDA_VISIBLE_DEVICES=$GPU SGLANG_ENABLE_JIT_DEEPGEMM=0 exec python3 -m sglang.launch_server \
  --model-path "$MODEL" --host 127.0.0.1 --port "$PORT" --mem-fraction-static "$MEM" "$@"
