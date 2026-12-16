#!/usr/bin/env bash
# Run from the repository root with both frozen model servers already running.
# PYTHON must point at an environment with Tantivy, Torch and Transformers.
set -euo pipefail
out=${1:?pass a new output directory, for example data/pilot-run1}
python=${PYTHON:-python3}
export HF_HUB_OFFLINE=1
mkdir "$out"
cat eval/{demo,dev_pilot,dev_wave2}_questions.jsonl > "$out/questions.jsonl"
cat eval/{demo_gold_v2,dev_pilot_gold,dev_wave2_gold}.jsonl > "$out/gold.jsonl"

function run_candidate() {
    local dir=$1 config=$2 questions=$3 gold=$4
    shift 4
    "$python" -m medharness run --config "$config" --questions "$questions" --out "$dir" "$@"
    test ! -s "$dir/errors.jsonl"
    "$python" -m medharness score "$dir" --gold "$gold" --judge configs/judge_v2.toml
    "$python" -m medharness recall "$dir" --gold "$gold"
    "$python" -m medharness diagnose "$dir" --gold "$gold" > "$dir/diagnose.jsonl"
}

function run_pair() {
    local dir=$1 questions=$2 gold=$3
    run_candidate "$dir/base" configs/s0_q35.toml "$questions" "$gold"
    run_candidate "$dir/paired" configs/s0_q35_guarded.toml "$questions" "$gold" --plans-from "$dir/base/plans.jsonl"
    cmp "$dir/base/plans.jsonl" "$dir/paired/plans.jsonl"
    "$python" -m medharness compare --v2 --w 1 "$dir/base" "$dir/paired"
}

run_pair "$out" "$out/questions.jsonl" "$out/gold.jsonl"
run_candidate "$out/live" configs/s0_q35_guarded.toml "$out/questions.jsonl" "$out/gold.jsonl"
run_pair "$out/mechanism" eval/dev_mechanism_questions.jsonl eval/dev_mechanism_gold.jsonl
