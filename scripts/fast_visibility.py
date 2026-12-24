"""Offline structural audit for the disclosed A inputs only. Never invokes a model.

The historical plan is a conditioning input for the coverage audit only. No model
decisions are fabricated. Every screen preview is tested in a fixed block of at
most seven consecutive previews including itself. No post-selection evidence
or answer is needed. These are conditional windows, not predictions of selection.
"""
from hashlib import sha256
import json
from pathlib import Path

from medharness import fast_evidence as e
from medharness._writer_contract import line, require
from medharness.pipeline import Harness, State

MANIFEST = Path(__file__).resolve().parents[1] / 'docs/fast_dev_a.sha256'
PIN = '09f1142f7e1c5d4b8b4ee607e8a76beee694a932fac1bd08c780742cb05044e0'


def initial(raw):
    # Parse only the prefix through docs and the first three generation events.
    prefix = raw.split(b'\n "rounds":', 1)[0]
    require(prefix.endswith(b',') and b'\n "events":' not in prefix, 'unexpected layout')
    t = json.loads(prefix[:-1] + b'}')
    require(set(t) == {'qid', 'question', 'plan', 'docs'}, 'unexpected fields')
    events = raw.split(b'\n "events": [', 1)[1].decode().lstrip()
    for stage in ('plan', 'retrieve', 'select'):
        event, end = json.JSONDecoder().raw_decode(events)
        require(event['stage'] == stage, 'initial stage order')
        events = events[end:].lstrip(', \n')
        if stage == 'plan':
            require(event['plan'] == t['plan'], 'different plan')
        if stage == 'retrieve':
            require(event['round'] == 0 and event['tag'] == 'initial', 'not initial')
            expected = event['total_docs']
    s = State(t['qid'], t['question'], plan=t['plan'], rounds=[{}])
    for k, d in t['docs'].items():
        if '0' not in d['rounds']:
            continue
        # Later retrieval can add passages. Exclude all passages and any later attributes.
        s.docs[k] = {key: d[key] for key in ('key','pmid','pmcid','title','authors','pub_types','year','abstract')}
        s.docs[k].update(rounds={'0': d['rounds']['0']}, passages={})
    require(len(s.docs) == expected, 'round membership drift')
    return s, event


def audit(s, before):
    probes = s.plan['facets'] + s.plan['queries']
    keys, rank = e.frontier(s, probes)
    preview, links = e.menu(s, keys)
    visible = list(links.values())
    all_docs = sorted(s.docs, key=lambda k: (-s.docs[k]['rounds']['0'], k))
    ranks = {k: i for i,k in enumerate(all_docs, 1)}
    require(all_docs[:len(before['pool'])] == before['pool'], 'historical cutoff mismatch')
    h = Harness.__new__(Harness)  # spans_of needs no index or model
    windows, locations = [], {}
    for start in range(0, len(visible), 7):
        block = visible[start:start + 7]
        reports, path, meter = e.window(h, s, block, s.plan['facets'], {})
        windows.append(dict(reports=block, **meter, report_bytes=len(line(reports).encode())))
        for k in block:
            rows = [sid for sid in path.values() if s.spans[sid]['key'] == k]
            locations[k] = dict(rank=ranks[k], block=len(windows), conditional=rows,
                                total_abstract_lines=len(h.spans_of(s.docs[k])) - int(bool(s.docs[k]['title'])))
    # A document with n rows consumes its last turn by round n. Even if it
    # comes last, any other report could have spent at most its n largest rows.
    # The top six such costs bound all possible co-selections without votes.
    sizes = {k: sorted((len(line([sp['text'], sp['section']]).encode()) + 18
                        for sp in h.spans_of(s.docs[k]) if sp['view'] != 'title'), reverse=True)
             for k in visible}
    for k, cost in sizes.items():
        others = sorted((sum(v[:len(cost)]) for d,v in sizes.items() if d != k), reverse=True)
        upper = sum(cost) + sum(others[:6])
        locations[k]['worst_case_line_byte_bound'] = upper
        guaranteed = upper <= windows[0]['line_budget']
        locations[k]['all_abstract_lines_if_selected'] = guaranteed
        if guaranteed:
            require(len(locations[k]['conditional']) == len(cost), 'line budget changed')
    extra = set(visible) - set(before['pool'])
    return dict(qid=s.qid, initial=len(s.docs), abstracts=len(rank), old_pool=before['pool'],
                old_lines=before['spans'], previews=len(visible), preview_bytes=len(line(preview).encode()),
                extra=len(extra), lost_pool=[k for k in before['pool'] if k not in visible],
                # An added paper without a title overlap is a risk signal only.
                extra_without_title_overlap=sum(not (e._terms(s.question) & e._terms(s.docs[k]['title']))
                                                for k in extra),
                windows=windows, reports=locations)


def main():
    pins = MANIFEST.read_bytes()
    require(sha256(pins).hexdigest() == PIN, 'unexpected panel')
    for entry in pins.decode().splitlines():
        digest, path = entry.split('  ')
        raw = (Path.home() / 'MedHarnessCompute' / path).read_bytes()
        require(sha256(raw).hexdigest() == digest, 'different input')
        s, before = initial(raw)
        record = audit(s, before)
        print(line(dict(sha256=digest, **record)))


if __name__ == '__main__':
    main()
