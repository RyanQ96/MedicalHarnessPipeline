"""Regenerate B1 from pinned project files. Answers and reference labels never enter public shards."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unicodedata import normalize

from scripts.benchmark_draw import ROOT, CLOSED, draw, encode, sha, FROZEN

BASE = 'ced3a33dd861ec924f530067981a51ee8e7f9906'
EF2_REV = '5b148661e86ed8500b9da28fd446588dd2f5c5f9'
AUDIT = '0e33ce9f222ee9f32d1fe472147916d4d41bc69ca26f841cb9ed703e8f8844f2'
GATE = '60d92d653be24c1b0185a2f84af633c407dc17fe024568f3d32cf84771bbedd0'
BATCH = {'devA': (6, 24), 'devB': (6, 24), 'confirm': (110, 451), 'sample': (6, 27)}
DEV = {'dev_pilot':'W0', 'dev_wave2':'W1', 'dev_mechanism':'W1',
       'dev_multisource':'W2', 'dev_linked':'W3'}
WAVES = {**DEV, 'w8_holdout':'W8', **{f'w{n}_extension':f'W{n}' for n in (9,10,11,12,14,16,17)}}
CATEGORIES = ('w19','w19b','ef2')
CONTROLS = ('alignment_controls', 'alignment_ranking', 'alignment_transfer', 'claim_scope_controls',
            'claim_scope_transfer', 'judge_contrasts', 'judge_v2_cases', 'ranking_study_transfer', 'w8_contrasts')


def check(ok, message):
    if not ok:
        raise ValueError(message)


def norm(text):
    return ' '.join(normalize('NFKC', text).casefold().split())


def unique(obj):
    out = {}
    for key, value in obj:
        check(key not in out, 'duplicate property')
        out[key] = value
    return out


def unpack(raw):
    return [json.loads(line, object_pairs_hook=unique) for line in raw.splitlines()]


def index(rows, key):
    result = {}
    for row in rows:
        idx = row[key]
        check(isinstance(idx, str) and re.fullmatch('[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,126}', idx)
              and idx not in result, 'invalid or duplicate id')
        result[idx] = row
    return result


def file_hash(path):
    with path.open('rb') as h:
        return hashlib.file_digest(h, 'sha256').hexdigest()


def fingerprint(obj):
    return sha(json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False).encode())


def project_label(row, records, demo):
    qid = row['qid']
    targets = index(row['nuggets'], 'id')
    ref = index([a for a in records if a['qid'] == qid and a['kind'] == ('trace' if demo else 'nugget')], 'target')
    check(targets and ref.keys() == targets.keys(), 'missing or extra target witness')
    active, exclusions, reasons = [], [], {}
    for label, gold in targets.items():
        witness = ref[label]
        item = dict(id=label, text=gold['text'])
        check(norm(item['text']) and not witness['errors'], 'invalid witness')
        if demo and witness['basis'] in ('partial', 'unknown'):
            check(witness['status'] == 'unscored', 'incorrect exclusion')
            exclusions.append(item)
            reasons[label] = witness['basis']
            continue
        check(witness['status'] == 'verified', 'invalid scored fact')
        if demo:
            check(witness['basis'] == 'full' and witness['groups'] and
                  all(gr['complete'] and gr['parts'] for gr in witness['groups']), 'missing demo evidence')
        else:
            check(gold['source_pmid'] == witness['pmid'] and witness['pmid'] in row['pmids'] and
                  gold['source_span'] == witness['reconstructed'], 'source text drift')
        active.append(item)
    check(active, 'unscorable question')
    events = []
    for i, e in enumerate(row['conflicts'], 1):
        if 'left' in e or 'right' in e:
            check(e['left'] in targets and e['right'] in targets and e['left'] != e['right'], 'invalid conflict sides')
        events.append(dict(id=e.get('id', f'c{i}'), text=e['text']))
    index(events, 'id')
    cca = ('diagnostic' if demo else 'positive' if events else
           'negative' if row.get('contrast_reason', '').strip() else 'unannotated')
    return dict(qid=qid, question=row['question'], nuggets=active, excluded_nuggets=exclusions,
                conflicts=events), reasons, cca


def verify_disjoint(rows):
    keys, docs = {}, {}
    for row in rows:
        k = norm(row['topic_family'])
        check(k and k not in keys, 'shared topic family requires split review')
        keys[k] = row['qid']
        check(row['pmids'], 'empty PMID list')
        for article in set(row['pmids']):
            check(article not in docs, 'shared source requires split review')
            docs[article] = row['qid']
    return len(keys), len(docs)


def snapshot(ef2):
    inputs = {}
    def read(path):
        name = (str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else
                'ef2@' + EF2_REV + '/' + path.name)
        raw = path.read_bytes()
        inputs[name] = sha(raw)
        return raw

    for name, digest in [('B1-scope.md', FROZEN), ('B1-gate.md', GATE)]:
        check(sha(read(ROOT / 'docs/benchmark' / name)) == digest, 'protocol drift')
    source = read(ROOT / 'data/benchmark_sources/audit.json')
    check(sha(source) == AUDIT, 'unrecognized B1 source audit')
    audit = json.loads(source, object_pairs_hook=unique)
    check(set(audit['primary']) == set(WAVES) | {'demo_w6'} and
          set(audit['diagnostic']) == set(CATEGORIES), 'wrong cohorts')
    check(all(not r['errors'] for v in audit.values() for ds in v.values() for r in ds['records']), 'source errors')
    # Discover new cohort files by name only: the unchanged sealed pair is not opened.
    discovered = {p.name.removesuffix('_questions.jsonl') for p in (ROOT/'eval').glob('*_questions.jsonl')}
    check(discovered == set(WAVES) | {'demo', 'w13_extension'}, 'new or missing cohort: register a new version')
    read(ROOT/'docs/results/2026-12-17-w6-trace.tsv')
    pilot = draw()
    roles = {q['info_need_id']: k for k, rows in pilot.items() for q in rows}
    check(len(roles) == 12 and not (CLOSED & roles.keys()), 'invalid pilot')
    inventory, answers, labels, project, seen = {}, {}, {}, [], set()
    cohorts = [(k, code, ROOT/'eval', k+'_') for k, code in WAVES.items()]
    cohorts.append(('demo_w6','SPARK',ROOT/'eval','demo_'))
    cohorts.extend((k, k.upper(), ef2 if k == 'ef2' else ROOT/'docs/results'/k, '') for k in CATEGORIES)
    for name, wave, folder, prefix in cohorts:
        demo = wave == 'SPARK'
        diagnostic = name in CATEGORIES
        questions = index(unpack(read(folder/(prefix+'questions.jsonl'))), 'info_need_id')
        gold = index(unpack(read(folder/(prefix+('gold_v2.jsonl' if demo else 'gold.jsonl')))), 'qid')
        check(questions.keys() == gold.keys(), 'unpaired question and gold')
        witnesses = audit['diagnostic' if diagnostic else 'primary'][name]['records']
        check(set(questions) == {r['qid'] for r in witnesses}, 'question not in source audit')
        if name == 'ef2':
            note = index(json.loads(read(ef2/'notebook.json'))['questions'], 'id')
            check(note.keys() == questions.keys(), 'EF2 archive mismatch')
        for qid, row in gold.items():
            text = questions[qid]['info_need']
            key = norm(text)
            check(text == row['question'] and key and key not in seen and qid not in inventory, 'duplicate or different prompt')
            seen.add(key)
            role = ('diagnostic' if diagnostic else 'sample' if demo else 'retired' if qid in CLOSED
                    else roles.get(qid, 'confirm'))
            if not (diagnostic or demo):
                project.append(row)
            label, excluded, cca = project_label(row, witnesses, demo)
            degree = ('w6_groups' if demo else 'raw_substring' if name in DEV else 'sentence_id')
            if name == 'ef2':
                check(note[qid]['question'] == text, 'EF2 question drift')
                history = [dict(path='ef2@'+EF2_REV+'/notebook.json', item=qid,
                                versions=sorted(note[qid]['arms']), sha256=fingerprint(note[qid]))]
            else:
                root = ROOT/'docs/questions'/wave
                history = []
                for p in [root/(qid+'.md'), *sorted(root.glob(qid+'-part-*.md'))]:
                    doc = p.read_bytes()
                    history.append(dict(path=str(p.relative_to(ROOT)), sha256=sha(doc),
                                        versions=re.findall(r'^### (A\d+)\s*$', doc.decode(), re.M)))
            answers[qid] = history
            inventory[qid] = dict(qid=qid, cohort=name, wave=wave, role=role, prior_exposure=True,
                                  question_sha256=sha(text.encode()), normalized_sha256=sha(key.encode()),
                                  topic=row.get('topic_family'), stratum=row.get('stratum'), pmids=sorted(row['pmids']),
                                  evidence_grade=degree, annotation_sha256=fingerprint(row),
                                  sourced=[n['id'] for n in label['nuggets']], excluded=excluded,
                                  cca='diagnostic' if diagnostic else cca, event_count=len(label['conflicts']),
                                  reference_status=row.get('gold_status', 'provisional'))
            if role in BATCH:
                labels[qid] = label
    check(len(inventory) == 158 and {q for q,d in inventory.items() if d['role']=='retired'} == CLOSED, 'catalog drift')
    families, papers = verify_disjoint(project)
    records = [inventory[q] for q in sorted(inventory)]
    counts = Counter(i['role'] for i in records)
    check(counts == dict(devA=6,devB=6,confirm=110,sample=6,retired=12,diagnostic=18), 'split drift')
    files = {'catalog.jsonl':encode(records), 'answer-index.jsonl':encode([{'qid':q,'archives':answers[q]} for q in sorted(answers)])}
    summary = {}
    for category, expected in BATCH.items():
        ids = [q['info_need_id'] for q in pilot[category]] if category in pilot else sorted(q for q,d in inventory.items() if d['role']==category)
        gs = [labels[q] for q in ids]
        check((len(gs), sum(len(g['nuggets']) for g in gs)) == expected, 'scoring denominator drift')
        qs = [dict(info_need_id=row['qid'],info_need=row['question']) for row in gs]
        files[category+'/gold.jsonl'] = encode(gs)
        files[category+'/questions.jsonl'] = encode(qs)
        if category in pilot:
            check(qs == pilot[category], 'public question mismatch')
        if category == 'confirm':
            chosen = sorted(ids, key=lambda q:(sha(('MH-B1-audit-v1|'+labels[q]['question']).encode()), q))[:12]
            files['confirm/independent-audit.jsonl'] = encode([dict(qid=q) for q in chosen])
        summary[category] = dict(questions=len(gs), targets=expected[1], excluded=sum(len(g['excluded_nuggets']) for g in gs),
                                 events=sum(len(g['conflicts']) for g in gs), cca=Counter(inventory[q]['cca'] for q in ids),
                                 questions_sha256=sha(encode(qs)), gold_sha256=sha(encode(gs)))
    check(Counter(reason for d in records for reason in d['excluded'].values()) == {'partial':3,'unknown':10}, 'wrong sample exclusions')
    controls = []
    for path in [ROOT/'eval'/f'{k}.jsonl' for k in CONTROLS]+[ROOT/'docs/results/w15'/k/'items.jsonl' for k in ('transfer','confirm')]:
        raw = read(path)
        controls.append(dict(file=str(path.relative_to(ROOT)), count=len(raw.splitlines()), sha256=sha(raw)))
    files['controls.jsonl'] = encode(controls)
    manifest = dict(version='B1', base=BASE, external_ef2=EF2_REV, protocols=[FROZEN,GATE],
                    provenance_sha256=AUDIT, counts=counts, sealed=[dict(cohort='W13',questions=18,content_read=False)],
                    source_families=families, distinct_project_pmids=papers,
                    batches=summary, inputs=inputs, files={k:sha(v) for k,v in files.items()})
    files['manifest.json'] = (json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False)+'\n').encode()
    return files


def publish(files, out, *, verify):
    if verify:
        for name, body in files.items():
            check((out/name).read_bytes() == body, 'snapshot changed: '+name)
    else:
        check(not out.exists(), 'refusing to replace a version')
        out.parent.mkdir(parents=True,exist_ok=True)
        with TemporaryDirectory(dir=out.parent) as tmp:
            for name, body in files.items():
                p = Path(tmp)/name
                p.parent.mkdir(parents=True,exist_ok=True)
                with p.open('xb') as file:
                    file.write(body)
            Path(tmp).rename(out)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['build','check'])
    parser.add_argument('--ef2',type=Path,required=True)
    args = parser.parse_args()
    files = snapshot(args.ef2.resolve())
    lock = ROOT/'docs/benchmark/B1-manifest.json'
    if lock.is_file() or args.action == 'check':
        check(lock.read_bytes() == files['manifest.json'], 'frozen manifest changed; issue another benchmark version')
    publish(files, ROOT/'data/benchmark/B1', verify=args.action=='check')
    data = json.loads(files['manifest.json'])
    print('B1',sha(files['manifest.json']),data['counts'])
    print({k:(v['questions'], v['targets'], v['excluded'], v['cca']) for k,v in data['batches'].items()})


if __name__ == '__main__':
    main()
