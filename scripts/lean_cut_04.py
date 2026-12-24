"""Four Reader cuts only. R2 tree supplies the core; be39343 supplies the sealed V3 oracle and helpers."""
import hashlib, json, os, sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORACLE = ROOT.parents[1] / 'fast-reader-r1-04'
HELPER = 'e6799c5a2ae247120ea6119c5e26c091d4a7dd6365eee659ec304b6c37427a1d'
HISTORY = 'acd753df3c7b1823aec51bb24d52e17abbdce74f652a68db011558dbc5d2766c'
R2 = 'c871718349dbe4b77feac127f8a0a83be2fcbf5d'
MANIFEST = 'bc9a91ebc2cc8228d7bf37072d0f7ba549cd02d958d2b6a8c5c43321fbd98a28'
CORE = 'e8b62be6de66b095f7e49c008e1eddbcad55efd222ad6393a0819d13fb5f8efc'


def locked(path, expected):
    data = path.read_bytes()
    if path.resolve() != path or hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('source_pin')
    return data


if __name__ == '__main__':
    if not (sys.flags.isolated and sys.dont_write_bytecode and os.environ.get('CUDA_VISIBLE_DEVICES') == ''
            and os.environ.get('HF_HUB_OFFLINE') == os.environ.get('TRANSFORMERS_OFFLINE') == '1'):
        raise SystemExit('offline environment required')

# Import the pinned R2 package first. The helper's generic fork resolves the same
# already-imported package. No module replacement, old candidate execution or global patch.
locked(ROOT / 'medharness/fast_core.py', CORE)
locked(ROOT / 'configs/fast_r2.toml', '01681aacef214858c1aeadacc8a23d8316c514569e098b32d9c118ca38b9bf1a')
locked(ROOT / 'docs/fast_r2/SHA256SUMS', MANIFEST)
path = ORACLE / 'scripts/fast_r1_cut_04.py'
source = locked(path, HELPER)
saved_path = sys.path[:]
try:
    sys.path.insert(0, str(ROOT))
    from medharness import cli, fast_core as compact, pipeline
    r = module_from_spec(spec_from_file_location('_sealed_cut_helpers_04', path))
    exec(compile(source, str(path), 'exec'), vars(r))
finally:
    sys.path[:] = saved_path
OnlyInitial, events_equal, Boundary, verify_cut = r.OnlyInitial, r.events_equal, r.Boundary, r.verify_cut
check, wire, sha, pin, IDS = r.check, r.wire, r.sha, r.pin, r.IDS
check(r.compact is compact and r.pipeline is pipeline and all(Path(m.__file__).resolve().parent == ROOT / 'medharness'
      for m in (compact, cli, pipeline, compact.p, compact.evidence, r.export)), 'wrong_tree')


def differential(old, new):
    projected = json.loads(old)
    suffix = '\nReturn at most eight observations. ' + compact.GAP
    check(projected['messages'][0]['content'] == compact.READ + suffix, 'old_system')
    projected['messages'][0]['content'] = compact.READ_POINTERS + suffix
    schema = projected['response_format']['json_schema']['schema']
    item = schema['properties']['observations']['items']
    for name in ('outcome', 'comparison', 'text'):
        check(item['properties'].pop(name) == {'type': 'string'}, 'old_schema')
        item['required'].remove(name)
    check(item['required'] == list(item['properties']) == ['facet', 'result', 'context']
          and item['additionalProperties'] is False and old != new and wire(projected) == new, 'unexpected_change')
    r.Draft202012Validator.check_schema(schema)
    size = sum(len(m['content'].encode()) for m in projected['messages'])
    check(projected['max_tokens'] == 1088 and size + 1088 + 2048 <= compact.CONTEXT, 'context')
    return dict(new=sha(new), wire_new=len(new), messages=size, remaining=compact.CONTEXT-size-1088-2048)


def audit():
    names = 'pipeline fast_evidence fast_whole export full_writer _writer_contract primary relevance registry index prompts corpus cli'
    files = [f'medharness/{k}.py' for k in names.split()] + ['configs/fast_v3.toml']
    check(sha(json.dumps({p: sha((ROOT / p).read_bytes()) for p in files}, sort_keys=True).encode()) == r.COMMON,
          'shared_source')
    cfg = cli.load_config(ROOT / 'configs/fast_r2.toml')
    check(cfg['fast'] == dict(enabled=True, admission='qwen', whole='keyed', reader_overlap='result_first',
                              reader_pointers=True), 'r2_config')
    history = json.loads(locked(ORACLE / 'data/local/timing/r1-cut-04.json', HISTORY))
    slots = history['slots']
    script = sha(Path(__file__).read_bytes())
    if __name__ == '__main__':
        sys.addaudithook(r.guard)
    archive = r.Archive(r.V2, {x['ticket'] for row in slots for x in row['v3_receipts'][:2]}, IDS)
    cuts = {}
    for i, (qid, row) in enumerate(zip(IDS, slots, strict=True), 1):
        original = row.pop('seal')
        check(pin(row) == original and row['slot'] == i and row['trace'] == archive.traces[qid], 'historical_pin')
        trace = r.V2 / 'traces' / (qid + '.json')
        r.ALLOWED.add(trace)
        raw = r.read(trace, row['trace'])
        # Decode only the initial fields and the five events preceding Read.
        initial = json.loads(raw.split(b',"spans":', 1)[0] + b'}')
        events = json.loads(b'[' + raw.split(b',"events":[', 1)[1].split(b',{"stage":"fast_read",', 1)[0] + b']')
        snapshot = r.initial(dict(initial, events=events))
        check(sha(snapshot) == row['initial_sha256'] and initial['qid'] == qid, 'initial_pin')
        refs = row['v3_receipts']
        calls = [archive.call(qid, ref, j) for j, ref in enumerate(refs[:2], 1)]
        prefix = tuple(wire(dict(ticket=x['ticket'], stage=x['stage'], request_sha256=x['request_sha256'],
                                 value_sha256=x['value_sha256'], response=x['response'])) for x in calls)
        check([sha(p) for p in prefix] == row['prefix_sha256'], 'two_receipts')
        new, before = r.fork(cfg, snapshot, calls, events)
        check(sha(before) == row['before_read_sha256'], 'window_drift')
        batch, index = refs[2]['ticket'].rsplit('-', 1)
        check(batch == archive.batch and refs[2]['stage'] == 'read' and refs[2]['request_sha256'] == row['control'], 'old_read')
        path = r.V2 / 'public' / f'{int(index):05d}.request'
        r.ALLOWED.add(path)
        delta = differential(r.read(path, row['control']), new)
        rec = dict(row, **delta, candidate=R2, oracle_seal=original)
        cut = Boundary(snapshot, before, prefix, new, dict(rec, seal=pin(rec)))
        verify_cut(cut, pin(rec))
        cuts[qid] = cut
    report = dict(scope='clinical_1_to_4_read_request_only', candidate=R2, core=CORE, manifest=MANIFEST, script=script,
                  helper=HELPER, history=HISTORY, historical_controls=24, historical_replayed_here=0,
                  reusable=8, invalidated=16, candidate_read_replies=0, fresh_retrievals=0, new_calls=0,
                  first_difference='read', authorized=False, slots=[cut.receipt for cut in cuts.values()])
    return dict(report, epoch=pin(report)), cuts


if __name__ == '__main__':
    print(wire(audit()[0]).decode())
