"""Pinned, read-only 37-call control checks; no client and no document search."""
from hashlib import sha256
import json
from pathlib import Path

from medharness import export, fast_core, pipeline
from scripts.batch04 import metrics
from scripts.batch04.dispatch import encode, QWEN

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT.parent / 'fast-launch-09b/once-devA-fast-v2/batch'
V3 = ROOT.parent / 'fast-suffix-06/once-v3-A125'
BASE = '523c21f99fefdff1cc092b1761efbad7b5191bb3'
BASE_DIGEST = '53fa8fc14035d37befb301737bf83ff11b372e6b6aea6feacc281ba2b1d5b00c'
FINAL = '381ccaa47a196d596972dd16c5d2ad7e3f669c8217b0a6a4bc5e426ec9660488'
COMBINED = '61e4cce6524e5431793406152417e39b401cb0f9df6af4bcec92ddf0d97ab2ff'
V2_BATCH = '6481b7a9f818d8b9da325ec166a348c4dd74dfbc6d8dcf5cc90efa369fb7442a'
V3_BATCH = 'fd80ef5c375e3b76c69d3f216fbd398dab49783f84339176984dd7cd36982ca2'
PREVIOUS = '62217e1d69ce5100c12c3e19f2b8cf4d7d87e681a65c21db7f07e4f9fea18bda'
IDS = ['W12_EXT_01', 'W16_EXT_03', 'W14_EXT_11', 'W17_EXT_07', 'W12_EXT_15', 'W17_EXT_11']
INCREMENTAL = [IDS[i] for i in (0, 1, 4)]
TAIL = ['fast_write', 'fast_local', 'fast_whole']


class Unknown(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise Unknown(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def pin(obj):
    return digest(encode(obj).encode())


def pinned(path, expected):
    require(not path.is_symlink() and path.is_file(), 'missing_or_symlink')
    data = path.read_bytes()
    require(digest(data) == expected, 'hash_mismatch')
    return data


def sources():
    modules = 'pipeline fast_core fast_evidence fast_whole _writer_contract full_writer export index prompts corpus primary relevance registry'
    names = [f'medharness/{n}.py' for n in modules.split()] + [
        'scripts/batch04/metrics.py', 'scripts/batch04/dispatch.py', 'scripts/batch04/runner.py']
    actual = {n: digest((ROOT / n).read_bytes()) for n in names}
    require(digest(json.dumps(actual, sort_keys=True).encode()) == BASE_DIGEST, 'source_drift')
    require(all(Path(m.__file__).resolve().is_relative_to(ROOT) for m in
                (pipeline, fast_core, fast_core.evidence, metrics)), 'wrong_tree')
    return dict(base_digest=BASE_DIGEST, script=digest(Path(__file__).read_bytes()))


def ref(r):
    return dict(ticket=r['ticket'], stage=r['tag'][5:], request_sha256=r['request_sha256'],
                value_sha256=r['value_sha256'])


def merge(qid, old, new, previous, batches):
    split = qid in INCREMENTAL
    head = ['fast_plan', 'fast_screen', 'fast_read'] + (['fast_supplement'] if qid == IDS[4] else [])
    require(previous['qid'] == qid and previous['full_reuse'] is (not split), 'origin')
    for calls, batch, tags in ((old, batches[0], head + ([] if qid == IDS[1] else TAIL)),
                               (new, batches[1], TAIL if split else [])):
        require([r['tag'] for r in calls] == tags, 'stage_order')
        for i, r in enumerate(calls, 1):
            require(r['batch'] == batch and r['qid'] == qid and r['ordinal'] == i
                    and r['ticket'] == f"{batch}-{r['index']}" and r['replayable'] and r['dispatched']
                    and r['model'] == QWEN and not r['error'] and r['finish'] == 'stop'
                    and r['usage_known'] and r['request_known'] and r['value_sha256']
                    and digest(r['raw']) == r['request_sha256'], 'ticket_mismatch')
    kept = old[:len(head)] if split else old
    require([ref(r) for r in kept] == previous['prefix'] and
            [r['ticket'] for r in old[len(kept):]] == previous['invalidated'], 'prefix_pin')
    if split:
        require(new[0]['request_sha256'] == previous['branch']['next_sha256'], 'suffix_pin')
    return kept + new


def restore_history(s, trace, calls):
    """This late check must never supply evidence to the Reader proof."""
    require(len(s.events) == len(trace['events']), 'event_count')
    used = 0
    for event, old in zip(s.events, trace['events'], strict=True):
        require(event['stage'] == old['stage'], 'event_order')
        event['seconds'] = old['seconds']
        if 'attempt' in event:
            r = calls[used]
            used += 1
            require(old['usage']['ticket'] == r['ticket'] and event['stage'] == r['tag']
                    and event['attempt']['request_sha256'] == r['request_sha256']
                    and event['attempt']['outcome'] == 'ok', 'trace_ticket')
            for key in ('usage', 'attempt'):
                event[key]['seconds'] = old[key]['seconds']
            event['usage']['ticket'] = r['ticket']
            if 'origin' in old:
                require(old['origin'] == ('suffix' if r['tag'] in TAIL else 'prefix'), 'receipt_origin')
                event['origin'] = old['origin']
        if event['stage'] == 'fast_summary':
            event['wall_seconds'] = old['wall_seconds']
        checked = dict(event)
        if event['stage'] in ('fast_bind', 'fast_summary') and 'reader_overlap' not in old:
            require(s.qid not in INCREMENTAL and checked.pop('reader_overlap') == 'result_first'
                    and not checked.pop('normalized', []), 'unexpected_reader_change')
        require(checked == old, 'event_drift')
    require(used == len(calls) and s.cost() == trace['cost'], 'historical_usage')
    require(all(v == trace[k] for k, v in vars(s).items() if k != 'events'), 'state_drift')


def render(s, row):
    meta = json.loads(row)['metadata']
    args = meta['team_id'], meta['submission_id']
    data = export.render(s, *args, 'record_id') if s.answer else export.empty_row(s.qid, s.question, *args)
    return (encode(data) + '\n').encode()
