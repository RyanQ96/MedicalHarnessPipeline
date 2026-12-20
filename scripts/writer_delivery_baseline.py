"""Verify the real, pre-Writer comparator without reading P7 answers, votes or targets.

Run at the delivery worktree root with --check (or --create once), pointing at
local retired checkpoints, their original run directory, and the P7 CPU inputs.
The historical comparison is a regression reference, not a rerun of a current
config.  Stage-local R and the real unmodified end-to-end path are distinct.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from medharness import export


MANIFEST = Path('docs/results/writer_delivery/original.json')
PANEL = Path('docs/results/p7/panel.json')
PANEL_DIGEST = '3e8a17221eb3cdefae20c7444286f09e1567f273f58939b2143440af0d82b3ae'


def digest(value):
    return sha256(value).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()


def check(condition, name):
    if not condition:
        raise ValueError(name)


def unique_by(rows, fn):
    indexed = {fn(r): r for r in rows}
    check(len(indexed) == len(rows), 'duplicate identifier')
    return indexed


def inspect_original(state, reference, raw_control):
    full = state.answer
    short = raw_control['sentence_support']
    check(full[:len(short)] == short, 'control no longer matches selected prefix')
    for answer, expected in [(full, reference), (short, raw_control['rendered'])]:
        meta = expected['metadata']
        view = SimpleNamespace(qid=state.qid, question=state.question, docs=state.docs,
                               spans=state.spans, answer=answer)
        rendered = export.render(view, meta['team_id'], meta['submission_id'])
        check(rendered == expected, 'render mismatch: '+state.qid)
    remaining = full[len(short):]
    return dict(original_sentences=len(full), selected_sentences=len(short),
                extra_report_counts=[len({state.spans[s]['key'] for s in a['spans']}) for a in remaining],
                original_sha256=digest(canonical(reference)),
                original_bindings_sha256=digest(canonical(full)),
                selected_sha256=digest(canonical(raw_control['rendered'])))


def build(archive, data):
    check(digest(PANEL.read_bytes()) == PANEL_DIGEST, 'precommitted P7 panel drift')
    panel = json.loads(PANEL.read_bytes())
    questions = [r['question_sha256'] for r in panel['panel']]
    check(len(set(questions)) == len(questions) == 6, 'incomplete panel')
    cases, files = {}, {}
    for tag, wave, arm in [('p1', 'w16', 'A'), ('p2', 'w14', 'B2'), ('p3', 'w12', 'G')]:
        checkpoint = data/tag/'checkpoint'
        base = (checkpoint/'paths.jsonl').read_bytes()
        check(digest(base) == panel['checkpoints'][tag], 'checkpoint drift '+tag)
        published = (archive/wave/'run'/arm/'answers.jsonl').read_bytes()
        audit = json.loads((checkpoint/'audit.json').read_bytes())
        check(digest(published) == audit['source_sha256']['answers'], 'archive drift '+tag)
        files[tag] = dict(wave=wave, arm=arm, input=digest(base), archive=digest(published))
        old = unique_by([json.loads(line) for line in published.splitlines()],
                        lambda a: a['metadata']['info_need_id'])
        frozen = unique_by([json.loads(line) for line in base.splitlines()], lambda r: r['qid'])
        check(set(frozen) == set(old), 'incomplete original archive')
        for qid, record in frozen.items():
            q = digest(record['question'].encode())
            if q not in questions:
                continue
            n = questions.index(q)+1
            check(q not in cases and record['arm'] == arm and
                  panel['ledger'][q]['cohort'] == tag, 'wrong source')
            folder = data/'p7'/'inputs'/str(n)
            from medharness import full_writer
            payload, aliases, _ = full_writer.project(SimpleNamespace(**record))
            check(payload == json.loads((folder/'visible.json').read_bytes()), 'visible card drift')
            check(aliases == json.loads((folder/'render.json').read_bytes())['aliases'], 'alias drift')
            protocol = full_writer.protocol
            for order_arm in ('A', 'B'):
                wire = protocol.wire('write', protocol.WRITE, payload, protocol.schema(payload, order_arm))
                check(wire == (folder/(order_arm+'.request')).read_bytes(), 'Writer POST drift')
            control = json.loads((folder/'R_export.json').read_bytes())
            selected = [record['candidates'][k] for k in record['selected']]
            check(control['sentence_support'] == selected, 'unexpected control change')
            cases[q] = dict(qid=qid, panel_index=n, cohort=tag,
                            **inspect_original(SimpleNamespace(**record), old[qid], control))
    check(set(cases) == set(questions), 'unmatched question')
    return dict(panel_sha256=PANEL_DIGEST, sources=files, cases=[cases[q] for q in questions])


def verify_development_baseline():
    from medharness.cli import load_config

    config = load_config('configs/w15_recheck.toml')
    check(digest(canonical(config)) == '5de175be42e770007b9799cee10be552e49ca172f4893763a6d41a53d7979d79',
          'current development comparator drift')


def main():
    verify_development_baseline()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', required=True, type=Path)
    parser.add_argument('--data', required=True, type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--check', action='store_true')
    action.add_argument('--create', action='store_true')
    args = parser.parse_args()
    result = build(args.archive, args.data)
    raw = (json.dumps(result, indent=2, sort_keys=True)+'\n').encode()
    if args.create:
        MANIFEST.parent.mkdir(parents=True, exist_ok=True)
        with MANIFEST.open('xb') as f:
            f.write(raw)
    else:
        check(MANIFEST.read_bytes() == raw, 'original manifest drift')
    print(digest(raw))
    for row in result['cases']:
        print(row['qid'], row['original_sentences'], row['selected_sentences'], row['extra_report_counts'])


if __name__ == '__main__':
    main()
