"""ES8 second stage only. Privileged source locations and physical budgets, never preferences."""
import argparse
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
import re
import subprocess
import tarfile

from prior import ARCHIVE, HERE, WINDOWS, compatible, costed, initial, w


def round_zero(states, targets):
    # Boolean initial retrieval membership only. Do not inspect later events or any ranking value.
    names = {f'run/D/traces/W11_EXT_{q}.json':q for q in WINDOWS}
    found = {}
    with subprocess.Popen(['zstd','-dc',str(ARCHIVE/'run-traces.tar.zst')], stdout=subprocess.PIPE) as p:
        with tarfile.open(fileobj=p.stdout,mode='r|') as stream:
            for member in stream:
                if member.name not in names:
                    continue
                q = names.pop(member.name)
                raw = w.checked(stream.extractfile(member).read(),states[q]['trace'])
                doc = json.loads(raw)['docs'].get(targets[q]['pmid'])
                found[q] = doc if doc and '0' in doc['rounds'] else None
    assert not names
    return found


def quoted(ids, text, pmid, abstract):
    if not ids:
        assert not text
        return []
    idx = [int(x.split('#a')[1]) for x in ids]
    assert ids == [f'{pmid}#a{n}' for n in range(idx[0],idx[0]+len(ids))]
    if abstract:
        assert text in abstract and w.corpus.sentences(text)==w.corpus.sentences(abstract)[idx[0]:idx[-1]+1]
    return idx


def run():
    locked = json.loads(w.checked((HERE/'locked.json').read_bytes(),
        '8d1652bed04059b46dda34756aeff7130c1aec3a072e6810f0dde1c94672b560'))
    src = w.checked((ARCHIVE/'locked/gold.jsonl').read_bytes(),
        'ea4e64f89a532167a1164771d8a924d4f8744add65fe9c84184499e2fbeb2fe4')
    refs = {g['qid'][-2:]:g for g in map(json.loads,src.splitlines())
            if g['qid'] in {'W11_EXT_'+n for n in WINDOWS}}
    target = json.loads((HERE/'localization.json').read_text())
    states = initial()
    assert states.keys() == target.keys() == refs.keys() == locked['windows'].keys()
    first = round_zero(states,target)
    count, tool = w.tokenizer()
    assert tool==locked['tokenizer']
    out = {}
    for q,s in states.items():
        l, g, spec = locked['windows'][q], refs[q], target[q]
        assert s['map']==l['emap'] and s['trace']==l['trace'] and s['question']==g['question']
        assert s['pool']==l['pool'] and w.digest(w.canonical(s['body']))==l['stop_digest']
        key = spec['pmid']
        ref, = [d for d in g['sources'] if d['source_pmid']==key]
        abstract = first[q]['abstract'] if first[q] else None
        if first[q]:
            assert w.digest(abstract.encode())==ref['abstract_sha256'] and first[q]['title']==ref['source_title']
        where = ('visible' if key in s['docs'] else 'pool' if key in s['pool'] else
                 'round_zero_only' if first[q] else 'no_round_zero_record')
        assert where not in ('visible','pool') or first[q]
        scope = quoted(ref['scope_ids'],ref['source_scope'],key,abstract)
        name = quoted(ref.get('study_identifier_ids'),ref.get('study_identifier_span'),key,abstract)
        ranges = [quoted(n['source_span_ids'],n['source_span'],key,abstract)
                  for n in g['nuggets'] if n['source_pmid']==key]
        assert spec['result'] in ranges
        ids = {sid:e for e,sid in l['emap'].items()}
        def loc(seq):
            return {f'{key}#a{i}':ids.get(f'{key}#a{i}') for i in seq}
        reg = [a.upper()+b for a,b in re.findall(r'\b(NCT|ISRCTN)[ -]?(\d{8})\b',ref.get('study_identifier_span') or '',re.I)]
        overlaps = {t:locked['registrations'][t] for t in reg if t in locked['registrations']}
        aliases = [[r,d['key']] for r,v in states.items() for d in v['docs'].values()
                   if w.norm(d.get('title') or '')==w.norm(ref['source_title']) and d['key']!=key]
        row = out[q] = dict(prior=l['prior']['prior'], decision=spec['decision'], pmid=key, level=where,
            title=ref['source_title'], year=ref['source_year'], abstract_checked=bool(abstract),
            scope=loc(scope), identifier=loc(name), result=loc(spec['result']),
            report_quote_ranges=ranges, registry=reg, shared_identifiers=overlaps, other_title_matches=aliases,
            preselected_same=key==l['prior']['report'], pair_matched=l['comparable'], witness_checks=[])
        if where!='visible':
            assert spec['decision']=='switch' and not spec.get('witnesses')
            continue
        assert row['preselected_same'] and l['stop_tokens']==count(s['body'])
        choices = costed(s,key,count,l['stop_tokens'])
        for a,b in zip(spec.get('witnesses',[]),spec.get('controls',[]),strict=True):
            witness, control = choices[tuple(a)],choices[tuple(b)]
            assert witness['within'] and control['within']
            matches = [x['ids'] for x in choices.values() if compatible(witness,x)]
            row['witness_checks'].append(dict(witness=witness, contrast=control,
                originally_nominated=witness==l['actions'].get('A') and control==l['actions'].get('B'),
                matched=compatible(witness,control), all_cost_matched_alternatives=matches))
    return dict(levels=dict(Counter(r['level'] for r in out.values())),
                decisions=dict(Counter(r['decision'] for r in out.values())), windows=out)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--check',action='store_true')
    args=p.parse_args()
    raw=json.dumps(run(),ensure_ascii=False,indent=2)+'\n'
    path=HERE/'audit.json'
    if args.check:
        assert path.read_text()==raw
    else:
        with path.open('x') as f:
            f.write(raw)
    print(w.digest(raw.encode()))
