"""Optional Qwen-only screening. Dry plan unless separately and explicitly armed."""
import argparse
import json
import os
from pathlib import Path
import signal
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probe as p

TOKENIZER_SHA = '5f9e4d4901a92b997e463c1f46055088b6cca5ca61a6522d1b9f64c4bb81cb42'
WRAPPER_ALLOWANCE = 256  # design margin, not a measurement of chat framing


def plan(cap):
    p.require(cap in (2, 4), 'screen_cap')
    spec = p.plan('qwen', cap)
    del spec['single_warm_checks'], spec['steady']
    stages = []

    def add(group, shape, width, n):
        lanes = [shape] * width
        stages.append(dict(group=group, lanes=lanes, requests=n, seed=90000 + 100 * len(stages),
                           max_live_tokens=p.bound(lanes)))

    add('warm', 'short', 1, 1)
    add('screen', 'short', 1, 4)
    add('screen', 'short', 2, 4)
    add('warm', 'long', 1, 1)
    add('screen', 'long', 2, 2)
    if cap == 4:
        add('screen', 'short', 4, 8)
    total = sum(case['requests'] for case in stages)
    p.require(total <= 20, 'screen_budget')
    spec.update(screen=stages, client_requests_including_warm=total, steady_state=False)
    return spec


def token_audit(spec):
    """Count exactly the synthetic user strings, never apply a model/chat template."""
    data = p.pinned(p.D / 'a100-models/qwen/tokenizer.json', TOKENIZER_SHA)
    os.environ['TOKENIZERS_PARALLELISM'] = 'false'
    if sys.flags.no_site:
        env = Path.home() / '.conda/envs/sglang'
        p.require(Path(sys.prefix) == env, 'use_conda_sglang_for_cpu_token_audit')
        sys.path.append(str(env / 'lib/python3.12/site-packages'))
    import tokenizers

    tokenizer = tokenizers.Tokenizer.from_buffer(data)
    tokenizer.no_padding()
    tokenizer.no_truncation()
    counts = {}
    for _, lanes, n, seed in p.cases(spec):
        for i in range(n):
            shape = lanes[i % len(lanes)]
            text = json.loads(p.body('qwen', 'synthetic', shape, seed + i))['messages'][0]['content']
            size = len(tokenizer.encode(text, add_special_tokens=False).ids)
            _, low, high = p.SHAPES[shape]
            p.require(low <= size and size + WRAPPER_ALLOWANCE <= high, 'raw_input_budget')
            counts.setdefault(shape, []).append(size)
    return dict(tokenizers=tokenizers.__version__, sha256=TOKENIZER_SHA,
                measured='synthetic user text only', wrapper_margin=WRAPPER_ALLOWANCE,
                ranges={k: dict(n=len(v), minimum=min(v), maximum=max(v)) for k, v in counts.items()})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--cap', type=int, choices=(2, 4))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--audit-tokens', action='store_true')
    mode.add_argument('--execute-screen', action='store_true')
    parser.add_argument('--confirm-exclusive')
    args = parser.parse_args(argv)
    if args.execute_screen:
        if not args.cap or args.confirm_exclusive != f'00-cleared-qwen-screen-{args.cap}':
            parser.error('one explicit cap and separate 00 screening clearance required')
        spec = plan(args.cap)
        spec['token_audit'] = token_audit(spec)
        signal.signal(signal.SIGTERM, p.interrupt)
        signal.signal(signal.SIGINT, p.interrupt)
        return p.run(spec)
    arms = [plan(c) for c in (2, 4) if args.cap in (None, c)]
    if args.audit_tokens:
        for arm in arms:
            arm['token_audit'] = token_audit(arm)
        arms = [dict(cap=a['cap'], **a['token_audit']) for a in arms]
    print(json.dumps(dict(execute=False, synthetic=True, arms=arms), indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
