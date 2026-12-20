"""ES9. Gate before ablation. Authenticated initial fields only; no reference file in this module."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from research.marginal_terminal import prepare as w

ROOT = Path('/home/qiurui96/MedicalHarness/data/w11')
WINDOWS = '01 04 05 06 07 11 14 18 21 22 23 24'.split()


def historical(module, sha):
    return w.checked(subprocess.check_output(['git','show',f'{w.VERSION}:medharness/{module}.py'],
                                             cwd=w.ROOT), sha).decode()


def config():
    if not __debug__:
        raise RuntimeError('Do not disable assertions')
    w.checked(Path(w.__file__).read_bytes(),'742aeda4011169695540eb5ca317ca5172454402ad21f46e27a077e10118f170')
    cfg = w.validate(ROOT)
    assert cfg['retrieval']['docs']==30 and cfg['select']['spans']==36
    assert cfg['select']['context_docs']==4 and cfg['select']['max_per_doc']==10
    assert not cfg['select'].get('complementary') and not cfg['select'].get('read_trials')
    assert cfg['rerank']['depth']==256 and cfg['rerank']['rank_constant']==12 and cfg['rerank']['weight']==0.9
    assert not cfg['dense'].get('initial') and not cfg['policy']['max_rounds']
    historical('index','fc628914c7b9696edb4056da28fd105940e66b5310376869b5c305a3a1f2f082')
    historical('selection','2ba3ed900dd9d8ae3f2d50ffe008327844c0250096d5c3d1046379623f4e403f')
    return cfg


def inputs():
    manifest = w.ROOT/'docs/results/w11/trace-digests.sha256'
    rows = [x for x in manifest.read_text().splitlines() if x.split()[1].startswith('run/D/traces/')]
    w.checked(('\n'.join(rows)+'\n').encode(),'35ca40ab983ce73b407680e84ef3eaad1df4e90b3f3defe694e0d5b662a27e95')
    names = {f'run/D/traces/W11_EXT_{q}.json' for q in WINDOWS}
    expected = {p:h for h,p in map(str.split,rows) if p in names}
    rawq = w.checked((ROOT/'generation/questions.jsonl').read_bytes(),
                     'de9bb378b9d704aeadd4c9e5c8487a31547e96f09c860fcd96197ae7f0766cbd')
    questions = {v['info_need_id']:v['info_need'] for v in map(json.loads,rawq.splitlines())}
    with subprocess.Popen(['zstd','-dc',str(ROOT/'run-traces.tar.zst')],stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout,mode='r|') as tf:
            for m in tf:
                if m.name not in expected:
                    continue
                sha = expected.pop(m.name)
                t = json.loads(w.checked(tf.extractfile(m).read(),sha))
                q = Path(m.name).stem
                plan, ret, sel = t['events'][:3]
                assert [plan['stage'],ret['stage'],sel['stage']]==['plan','retrieve','select']
                assert ret['round']==0 and ret['tag']=='initial' and not ret.get('dense_hits')
                assert t['qid']==q and t['question']==questions[q]
                assert ret['queries']==plan['plan']['queries']+[questions[q]]
                scores = {k:d['rounds']['0'] for k,d in t['docs'].items() if '0' in d['rounds']}
                assert len(scores)==ret['total_docs']==ret['new_docs']
                # No passage content or final doc attributes enter the ranking comparison.
                docs = {k:{name:t['docs'][k][name] for name in ('key','title','abstract','pub_types','year')}
                        for k in scores}
                assert all(k==d['key'] for k,d in docs.items())
                assert len(sel['spans'])==len(set(sel['spans']))==36 and not sel['trials']
                assert not sel.get('sentence_logits')
                yield q[-2:],dict(sha=sha,scores=scores,docs=docs,question=questions[q],plan=plan['plan'],
                    rerank=ret['rerank'], top=ret['top'], pool=sel['pool'], chosen=sel['spans'],
                    candidate_count=sel['candidates'],
                    # Only for the separate observability check, not the policy or score replay.
                    passages={k:t['docs'][k]['passages'] for k in sel['pool']},
                    visible={i:t['spans'][i] for i in sel['spans']})
    assert not expected


def rank(values):
    return {k:i for i,k in enumerate(values,1)}


def reconstruct(s):
    scores = s['scores']
    ids,logits = s['rerank']['keys'],s['rerank']['logits']
    assert len(ids)==len(set(ids))==len(logits)==256 and set(ids)<=scores.keys()
    assert all(math.isfinite(x) for x in logits)
    # Stable sort preserves the logged pre-rerank order for equal neural logits.
    neural = rank([ids[i] for i in sorted(range(len(ids)),key=lambda i:-logits[i])])
    lexical = rank(ids)
    for k,v in scores.items():
        if k not in neural:
            lexical[k] = round(1/v - 12)
    assert sorted(lexical.values())==list(range(1,len(scores)+1))
    replayed = {k:1/(12+lexical[k])+(0.9/(12+neural[k]) if k in neural else 0.0) for k in scores}
    assert replayed==scores
    ordered = sorted(replayed,key=lambda k:(-replayed[k],k))
    assert ordered[:30]==s['pool'] and [[k,round(replayed[k],4)] for k in ordered[:30]]==s['top']
    return lexical,neural,ordered


def control(logits):
    """The sole intervention. The only identifiers seen here are opaque ordinal positions."""
    return sorted(range(len(logits)),key=lambda i:-logits[i])[:30]


def lock():
    config()
    projections = {}
    # Require *all* historical gate checks to pass before the first candidate output.
    for q,s in inputs():
        lexical,neural,order = reconstruct(s)
        projections[q] = (s['sha'],s['rerank']['keys'],s['rerank']['logits'],order[:30],
                          {k:len(d.get('abstract') or '') for k,d in s['docs'].items()},
                          len(order),s['scores'][order[29]]-s['scores'][order[30]])
    assert sorted(projections)==WINDOWS
    out = {}
    for q in WINDOWS:
        sha,ids,logits,pool,chars,n,margin = projections[q]
        keep = control(tuple(logits))
        alt = [ids[i] for i in keep]
        assert len(set(alt))==len(set(pool))==30
        out[q] = dict(sha=sha, round0=n, shortlist=len(ids), ties=len(ids)-len(set(logits)),
            neural_cut_tie=sorted(logits,reverse=True)[29]==sorted(logits,reverse=True)[30],
            fused_cut_margin=margin, pool=pool, control=alt, control_positions_zero_based=keep,
            added=[k for k in alt if k not in pool], removed=[k for k in pool if k not in alt],
            abstract_chars=[sum(chars[k] for k in window) for window in (pool,alt)])
    return out


def record(name, value, check):
    data = json.dumps(value,indent=2,ensure_ascii=False)+'\n'
    path = HERE/name
    if check:
        assert data==path.read_text()
    else:
        with path.open('x') as f:
            f.write(data)
    print(name,w.digest(data.encode()))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args()
    record('pools.json',lock(),args.check)
