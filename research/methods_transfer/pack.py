"""ES6 D-only archive projection. No verdict, candidate prose, score or answer inputs."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from secrets import token_hex
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from research.local_read.pack import choose

RANDOM = re.compile(r'\brandomi[zs]', re.I)
NUMBER = re.compile(r'%|\bCI\b|confidence interval|hazard ratio|risk ratio|odds ratio|\bP\s*[<=>]', re.I)
NCT = re.compile(r'\bNCT\d{8}\b', re.I)
CUES = [re.compile(x, re.I) for x in (
    r'\brandom(?:ly|i[zs]\w*)?\b|\bassign\w*',
    r'\b(?:versus|vs|placebo|control|comparator|sham|compared)\b',
    r'\b(?:patients?|participants?|adults?|subjects?|children|women|men|enroll\w*|eligib\w*)\b',
    r'\b(?:receiv\w*|treat\w*|intervention|administ\w*|therapy|dose|mg)\b',
    r'^(?:METHODS|DESIGN|INTERVENTIONS?|PARTICIPANTS?):')]


def actions(question, lines, anchor):
    order = list(lines)
    at = order.index(anchor)
    def rank(k):
        pos = order.index(k)
        return -sum(bool(c.search(lines[k])) for c in CUES), abs(pos-at), pos
    m = min((i for i in lines if i != anchor), key=rank)
    return dict(choose(question, lines, anchor, []), M=m)


def traces(root):
    raw = (root / 'generation/questions.jsonl').read_bytes()
    assert sha256(raw).hexdigest() == 'de9bb378b9d704aeadd4c9e5c8487a31547e96f09c860fcd96197ae7f0766cbd'
    qs = {r['info_need_id']: r['info_need'] for r in map(json.loads, raw.splitlines())}
    manifest = ROOT / 'docs/results/w11/trace-digests.sha256'
    subset = [r for r in manifest.read_text().splitlines() if r.split()[1].startswith('run/D/traces/')]
    assert sha256(('\n'.join(subset)+'\n').encode()).hexdigest() == '35ca40ab983ce73b407680e84ef3eaad1df4e90b3f3defe694e0d5b662a27e95'
    expected = {p: h for h, p in map(str.split, subset)}
    assert len(expected) == len(qs) == 24
    # Sequential compressed container; only declared D members are opened. Never extract to disk.
    with subprocess.Popen(['zstd', '-dc', str(root/'run-traces.tar.zst')], stdout=subprocess.PIPE) as p:
        with tarfile.open(fileobj=p.stdout, mode='r|') as tf:
            for member in tf:
                if member.name not in expected:
                    continue
                payload = tf.extractfile(member).read()
                if sha256(payload).hexdigest() != expected.pop(member.name):
                    raise ValueError('W11 D archive drift')
                q = Path(member.name).stem
                if RANDOM.search(qs[q]):
                    t = json.loads(payload)
                    assert t['qid'] == q and t['question'] == qs[q]
                    yield t
    if expected:
        raise ValueError('Missing W11 D members')


def first_reports(t):
    papers, unique = {}, set()
    for n, e in enumerate(t['events'], 1):
        if e['stage'] != 'study_map':
            continue
        key = e['key']
        doc = t['docs'][key]
        abstract = doc['abstract']
        if not (key.isdigit() and str(doc.get('pmid')) == key and abstract):
            continue
        lines = {k: t['spans'][k]['text'] for k in e['sources'] if t['spans'][k]['view'] == 'abstract'}
        if len(lines) < 3 or not all(re.fullmatch(re.escape(key)+r'#a\d+', i) and
                t['spans'][i]['key'] == key and abstract.count(s) == 1 for i, s in lines.items()):
            continue
        lines = dict(sorted(lines.items(), key=lambda kv: abstract.index(kv[1])))
        for finding, f in enumerate(e['findings'], 1):
            if len(f['result']) != 1 or f['result'][0] not in lines:
                continue
            a = f['result'][0]
            if not re.search(r'\d', lines[a]) or not NUMBER.search(lines[a]) or a in unique:
                continue
            unique.add(a)
            if key not in papers:
                papers[key] = dict(qid=t['qid'], question=t['question'], pmid=key, event=n, finding=finding,
                    year=doc['year'], registrations=sorted({x.upper() for x in NCT.findall(abstract)}),
                    lines=lines, offsets={i:[abstract.index(s),abstract.index(s)+len(s)] for i,s in lines.items()},
                    anchor=a, nominations=[], original_context=f['context'])
            papers[key]['nominations'].append(a)
    return list(papers.values())


def panel(root):
    reports = sorted([r for t in traces(root) for r in first_reports(t)],
                     key=lambda r: (r['qid'],r['event'],r['finding']))
    assert len(reports) == 33 and sum(len(r['nominations']) for r in reports) == 74
    assert sum(bool(r['original_context']) for r in reports) == 32
    # Union all shared registry IDs before filtering by year. Never assume missing IDs imply uniqueness.
    groups = {r['pmid']: {r['pmid'], *r['registrations']} for r in reports}
    assert len(groups) == len(reports)
    for group in list(groups.values()):
        linked = set().union(*(g for g in groups.values() if g & group))
        for k in linked & groups.keys():
            groups[k] = linked
    taken, counts = set(), Counter()
    for r in reports:
        years = re.findall(r'\b(?:19|20)\d\d\b', r['question'])
        cluster = sorted(groups[r['pmid']] & groups.keys())
        r['cluster'] = cluster
        if years and str(r['year']) not in years:
            status = 'year'
        elif set(cluster) & taken:
            status = 'linked'
        elif counts[r['qid']] >= 2:
            status = 'quota'
        else:
            status = 'included'
            taken.update(cluster)
            counts[r['qid']] += 1
        r['status'] = status
    return reports


def pack(root, salt):
    assert sha256((HERE.parent/'local_read/pack.py').read_bytes()).hexdigest() == '0761a1f577b104ef39b041fa40bf02c863197391d5d92502386c25fbdbe85944'
    packets, ledger = {}, []
    for r in panel(root):
        row = {k:v for k,v in r.items() if k not in ('question','lines','offsets','original_context')}
        ledger.append(row)
        if r['status'] != 'included':
            continue
        a, lines = r['anchor'], r['lines']
        decisions = actions(r['question'], lines, a)
        row.update(exposure=r['offsets'], original_context=r['original_context'], cards={})
        for arm, add in decisions.items():
            card = dict(question=r['question'], year=r['year'], A=lines[a], context=[lines[add]] if add else [])
            key = sha256((salt+json.dumps(card,sort_keys=True)).encode()).hexdigest()[:10]
            assert packets.setdefault(key,card) == card
            row['cards'][arm] = dict(id=key, add=add, chars=len(lines[add]) if add else 0,
                                     in_old=add in r['original_context'])
    assert 0 < len(packets) <= 48
    return {'packets.json':dict(sorted(packets.items())), 'mapping.json':dict(salt=salt, reports=ledger)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    salt = json.loads((HERE/'mapping.json').read_text())['salt'] if args.check else token_hex(16)
    for name, result in pack(args.root,salt).items():
        text = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
        path = HERE / name
        if args.check:
            if path.read_text() != text:
                raise ValueError('Changed ' + name)
        else:
            with path.open('x') as f:
                f.write(text)
        print(name, len(result), sha256(text.encode()).hexdigest())
