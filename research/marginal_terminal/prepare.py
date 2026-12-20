"""ES7a. Prepare the frozen W11 D first-writer counterfactuals, never call a model."""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
from itertools import permutations
import json
import os
from pathlib import Path
import re
from secrets import token_hex
import subprocess
import sys
import tarfile
import unicodedata

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from medharness import corpus, prompts

TOKENIZER = '/home/qiurui96/.cache/huggingface/hub/models--Qwen--Qwen3.5-35B-A3B/snapshots/2508b2437e382c605eb0fc52b83f5545960f6b4a'
VERSION = '3e92100fd1f691f6dba29abda59970d76a451bd0'
NCT = re.compile(r'\bNCT[0-9]{8}\b', re.I)


def canonical(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()


def digest(b):
    return sha256(b).hexdigest()


def checked(buf, h):
    if digest(buf) != h:
        raise ValueError('Input drift: ' + h)
    return buf


def words(s):
    return re.findall(r'\w+', unicodedata.normalize('NFKC', s).casefold())


def norm(s):
    return ' '.join(words(s))


def near(x, y):
    a, b = set(words(x)), set(words(y))
    return bool(a and b) and 5 * len(a & b) >= 4 * min(len(a), len(b))


def lex(s):
    return len(re.findall(r'\w+|[^\w\s]', s))


def tokenizer():
    if any(os.environ.get(k) != v for k, v in [('CUDA_VISIBLE_DEVICES',''), ('HF_HUB_OFFLINE','1'), ('TRANSFORMERS_OFFLINE','1')]):
        raise RuntimeError('Require offline CPU environment')
    from transformers import AutoTokenizer, __version__
    tok = AutoTokenizer.from_pretrained(TOKENIZER, local_files_only=True, trust_remote_code=False)
    def count(body):
        ids = tok.apply_chat_template(body['messages'], tokenize=True, add_generation_prompt=True,
                                      enable_thinking=False)
        return len(ids if isinstance(ids, list) else ids['input_ids'])
    return count, dict(snapshot=Path(TOKENIZER).name, transformers=__version__,
                       tokenizer=type(tok).__name__, template=digest(canonical(tok.chat_template)))


def validate(root):
    for name, h in [('corpus','f16da77b290d88b79dac3e67f594a36f9a376d6a5ee7489d79b4d68e862c5da4'),
                    ('prompts','c92e03949826064d438795d11a794c6d49913f3b7064b478dd96e33008851996')]:
        checked((ROOT/'medharness'/f'{name}.py').read_bytes(), h)
    for name, h in [('pipeline','bee78b5ae24324a3a161ad5e2b49f328824b3ba61738b1493456c2b7e9900b19'),
                    ('llm','0731c891e361bca2d18844f4c816a2cd96e9048f3e98aab43964469dbda480de')]:
        checked(subprocess.check_output(['git','show',f'{VERSION}:medharness/{name}.py'],cwd=ROOT), h)
    cfg = json.loads(checked((root/'run/D/manifest.json').read_bytes(),
                     '4cf01c7b8758188607e10733726ac55a17ffd8e8d7970ad652d44d18cfa839b7'))['config']
    assert not cfg.get('reader') and not cfg.get('question_graph') and not cfg.get('report_identity')
    assert cfg['compose']['precise'] and cfg['compose']['focused'] and cfg['compose']['check_intervals']
    return cfg


def first_rounds(root):
    raw = checked((root/'generation/questions.jsonl').read_bytes(),
                  'de9bb378b9d704aeadd4c9e5c8487a31547e96f09c860fcd96197ae7f0766cbd')
    qs = {r['info_need_id']:r['info_need'] for r in map(json.loads, raw.splitlines())}
    subset = [r for r in (ROOT/'docs/results/w11/trace-digests.sha256').read_text().splitlines()
              if r.split()[1].startswith('run/D/traces/')]
    checked(('\n'.join(subset)+'\n').encode(),'35ca40ab983ce73b407680e84ef3eaad1df4e90b3f3defe694e0d5b662a27e95')
    expected = {p:h for h,p in map(str.split, subset)}
    assert len(expected) == len(qs) == 24
    with subprocess.Popen(['zstd','-dc',str(root/'run-traces.tar.zst')], stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode='r|') as stream:
            for f in stream:
                if f.name not in expected:
                    continue
                h = expected.pop(f.name)
                t = json.loads(checked(stream.extractfile(f).read(), h))
                q = Path(f.name).stem
                assert q == t['qid'] and qs[q] == t['question']
                events = t['events'][:4]
                if ([e['stage'] for e in events] != ['plan','retrieve','select','compose']
                        or events[1]['round'] != 0 or events[1]['tag'] != 'initial'):
                    yield q, None
                    continue
                sel = events[2]
                sids = sel['spans']
                try:
                    spans = {sid:t['spans'][sid] for sid in sids}
                    docs = {s['key']:t['docs'][s['key']] for s in spans.values()}
                    assert sids and len(spans) == len(sids) and docs.keys() <= set(sel['pool'])
                    for sid, sp in spans.items():
                        verify_span(sid, sp, docs[sp['key']])
                except (KeyError, ValueError, AssertionError, IndexError):
                    yield q, None
                    continue
                usage = events[3].get('usage') or {}
                yield q, dict(question=qs[q], plan=events[0]['plan'], spans=spans, docs=docs, trace=h,
                              trials=bool(sel.get('trials')), registered=any(e.get('trial_blocks') for e in events[:3]),
                              historical_prompt=usage.get('prompt') if not usage.get('retried') else None)
    if expected:
        raise ValueError('Missing W11 D trace')


def verify_span(sid, sp, doc):
    key = doc['key']
    assert sp['id'] == sid and sp['key'] == key and sp['text'].strip()
    if sp['view'] == 'title':
        assert sid == key+'#t' and sp['text'] == doc['title']
    elif sp['view'] == 'abstract':
        assert sid.startswith(key+'#a') and corpus.sentences(doc['abstract'])[int(sid.split('#a')[1])] == sp['text']
    else:
        assert sp['view'] == 'fulltext'
        pid, n = sid.rsplit('.s', 1)
        p = doc['passages'][pid]
        assert corpus.sentences(p['text'])[int(n)] == sp['text'] and p['section'] == sp['section']


def header(doc):
    au = doc['authors'][0]+' et al.' if doc.get('authors') else 'Anon.'
    kinds = ', '.join(k for k in doc.get('pub_types', []) if k != 'Journal Article')[:60]
    return (f"Article: {au} {doc.get('year') or ''}. {doc.get('journal','')}. \"{doc.get('title','')}\""
            + (f' [{kinds}]' if kinds else ''))


def render(state, cfg, add=None):
    # Reproduce W11 first compose, not the later memory/revision pipeline. Do not load the harness.
    lines, emap, last = [], {}, None
    for i, (sid, sp) in enumerate(state['spans'].items(), 1):
        if sp['key'] != last:
            last = sp['key']
            lines.append(header(state['docs'][last]))
        where = f" ({sp['section']})" if sp['view'] == 'fulltext' and sp['section'] else ''
        lines.append(f"  [E{i}]{where} {sp['text']}")
        emap[f'E{i}'] = sid
    if add:
        eid = f'E{len(emap)+1}'
        lines.extend([header(state['docs'][add['paper']]), f"  [{eid}] {add['text']}"])
        emap[eid] = add['sid']
    c = cfg['compose']
    user = prompts.COMPOSE_USER.format(question=state['question'], facets='; '.join(state['plan']['facets']) or 'n/a',
            evidence='\n'.join(lines), min_sentences=c['min_sentences'], max_sentences=c['max_sentences'])
    schema = deepcopy(prompts.COMPOSE_SCHEMA)
    seq = schema['properties']['sentences']
    seq.update(minItems=c['min_sentences'], maxItems=c['max_sentences'])
    seq['items']['properties']['evidence'].update(minItems=1, items=dict(type='string', enum=list(emap)))
    system = prompts.COMPOSE_SYSTEM + prompts.PRECISE + prompts.FOCUSED + prompts.INTERVALS
    if state['trials']:
        system += prompts.TRIALS
    if state['registered']:
        system += prompts.REGISTERED_TRIALS
    llm = cfg['llm']
    body = dict(model=llm['model'], messages=[dict(role='system',content=system),dict(role='user',content=user)],
                seed=llm['seed'], temperature=llm['temperature'], max_tokens=c['max_tokens'],
                chat_template_kwargs=dict(enable_thinking=False),
                response_format=dict(type='json_schema',json_schema=dict(name='output',schema=schema)))
    return body, emap


def measure(body, count):
    messages = [m['content'] for m in body['messages']]
    return dict(prompt_tokens=count(body) if count else None, message_chars=sum(map(len,messages)),
                lexical=sum(map(lex,messages)), body_bytes=len(canonical(body)))


def identities(doc):
    keys = {k+':'+str(doc[k]).casefold() for k in ('pmid','pmcid','doi') if doc.get(k)}
    if doc.get('title'):
        keys.add('title:'+norm(doc['title']))
    keys.update(v.upper() for v in NCT.findall((doc.get('title') or '')+' '+(doc.get('abstract') or '')))
    return keys | {'key:'+doc['key']}


def clusters(states):
    groups = {}
    for state in states.values():
        if not state:
            continue
        for k, d in state['docs'].items():
            labels = identities(d)
            for name in tuple(labels):
                labels.update(groups.get(name, set()))
            for name in labels:
                groups[name] = labels
    return {name[4:]:v for name,v in groups.items() if name.startswith('key:')}


def previous():
    old = HERE.parent
    six = json.loads(checked((old/'methods_transfer/mapping.json').read_bytes(),
        '26db34f30cf944092f59d8abb0cc3519a7db70305c46abaff2f04b858b34c765'))['reports']
    five = json.loads(checked((old/'information_ceiling/mapping.json').read_bytes(),
        '5520a4a71849fcf75780542dad1ca7779f23bbfb1bc0f586e73568bffb71960d'))['sources']
    pmids = set(five) | {r['pmid'] for r in six}
    reg = {n for r in six for n in r['registrations']}
    packets = checked((old/'information_ceiling/packets.json').read_bytes(),
        'e17e100b61127a35d2c72a8c22e5e3ea061090bdd0c019af51963c754a89811e')
    reg.update(x.upper() for x in NCT.findall(packets.decode()))
    return {'pmid:'+v for v in pmids} | reg, {r['qid'] for r in six}


def all_lines(doc):
    text, k = doc['abstract'], doc['key']
    cursor, items = 0, []
    for i, line in enumerate(corpus.sentences(text)):
        start = text.find(line, cursor)
        if start < 0 or text[cursor:start].strip():
            return []
        cursor = start + len(line)
        if text.count(line) == 1:
            items.append(dict(paper=k, sid=f'{k}#a{i}', index=i, start=start, end=cursor, text=line,
                              chars=len(line), units=lex(line)))
    return [] if text[cursor:].strip() else items


def choose(state, doc, target, cfg, count, base_body, base_cost):
    """No judgments. Filter against the whole window before pairwise length matching."""
    k = doc['key']
    if not (k.isdigit() and str(doc.get('pmid')) == k and '0' in doc['rounds'] and doc.get('abstract')):
        return None, 'not_initial_pubmed'
    if 'year' in target and doc['year'] != target['year']:
        return None, 'year'
    if any(re.search(r'review|meta.analysis', x, re.I) for x in doc.get('pub_types', [])):
        return None, 'review'
    shown = [s for s in state['spans'].values() if s['key'] == k]
    prior = [s['text'] for s in shown]
    if not all(re.search(p, '\n'.join([header(doc), *prior]), re.I) for p in target['identity']):
        return None, 'identity'
    anchor = next((s for s in shown if s['view']=='abstract' and re.search(target['topic'],s['text'],re.I)), None)
    if not anchor:
        return None, 'topic'
    at = int(anchor['id'].split('#a')[1])
    novel = {w for w in words(state['question']) if len(w)>=3} - set(words(' '.join(prior)))
    visible = norm(' '.join(m['content'] for m in base_body['messages']))
    prior_lines = [v['text'] for v in state['spans'].values()] + [header(d) for d in state['docs'].values()]
    options, reasons = [], Counter()
    for x in all_lines(doc):
        s = x['text']
        if x['sid'] in state['spans'] or norm(s) in visible or any(near(s,v) for v in prior_lines):
            reasons['seen_or_similar'] += 1
            continue
        if not (40 <= x['chars'] <= 400 and 8 <= x['units'] <= 100):
            reasons['line_budget'] += 1
            continue
        body, _ = render(state,cfg,x)
        x['cost'] = measure(body,count)
        if count and not 0 < x['cost']['prompt_tokens'] - base_cost['prompt_tokens'] <= 256:
            reasons['prompt_budget'] += 1
            continue
        options.append(x)
    pairs = [(x,y) for x,y in permutations(options,2) if not near(x['text'],y['text'])
             and all(4*max(x[j],y[j]) <= 5*min(x[j],y[j]) for j in ('chars','units'))]
    if not pairs:
        return None, ('length_or_pair_overlap' if len(options)>=2 else 'fewer_than_two_new')
    x,y = min(pairs,key=lambda p:(-len(novel & set(words(p[0]['text']))),abs(p[1]['index']-at),
                                   abs(p[0]['chars']-p[1]['chars']),p[0]['index'],p[1]['index']))
    return dict(anchor=anchor['id'], eligible=len(options), pairs=len(pairs)//2,
                rejected=dict(reasons), actions={'STOP':None,'A':x,'B':y}), 'eligible'


def bibliography(doc):
    row = {k:doc.get(k) for k in ('key','pmid','pmcid','doi','title','year','pub_types')}
    row['registrations'] = sorted(t for t in identities(doc) if NCT.fullmatch(t))
    row['abstract_sha256'] = digest((doc.get('abstract') or '').encode())
    return row


def prepare(root, salt):
    if not __debug__:
        raise RuntimeError('Assertions are required')
    cfg = validate(root)
    targets = json.loads(checked((HERE/'targets.json').read_bytes(),
                         '969f905fc50ca9b9d50298cb09172b49417522c2d10b5d663790de8b96bc7903'))
    count, tool = tokenizer()
    prior, es6 = previous()
    states = dict(first_rounds(root))
    assert set(states) == set(targets) | es6 and not es6.intersection(targets)
    family = clusters(states)
    visible = {q:set().union(*(family[k] for k in s['docs'])) for q,s in states.items() if s}
    exposures = defaultdict(list)
    for q,s in sorted(states.items()):
        if s:
            for sid, sp in s['spans'].items():
                exposures[norm(sp['text'])].append([q,sid])
    cases, requests, ledger = {}, {}, {}
    selected_windows, selected_targets = set(), set()
    old_lines = set()
    for q in sorted(states):
        state = states[q]
        entry = ledger[q] = dict(valid=bool(state), reports={})
        if q in es6:
            entry['status'] = 'ES6'
            continue
        if len(cases) == 6:
            entry['status'] = 'quota_not_screened'
            continue
        if not state:
            entry['status'] = 'invalid_window'
            continue
        base, emap = render(state, cfg)
        cost = measure(base, count)
        hist = state['historical_prompt']
        entry.update(lines=len(emap), prior_overlap=sorted(visible[q] & prior),
                     history=hist, reconstructed=cost['prompt_tokens'],
                     parity=None if hist is None else hist == cost['prompt_tokens'])
        if visible[q] & selected_targets:
            entry['status'] = 'previous_target_in_state'
            continue
        entry['status'] = 'no_eligible_report'
        for k, doc in state['docs'].items():
            if family[k] & (prior | selected_windows):
                entry['reports'][k] = 'prior_family'
                continue
            sample, reason = choose(state, doc, targets[q], cfg, count, base, cost)
            entry['reports'][k] = reason
            if sample is None:
                continue
            entry['status'] = 'selected'
            selected_windows.update(visible[q])
            selected_targets.update(family[k])
            texts = {norm(s['text']) for s in state['spans'].values()}
            block = base['messages'][1]['content']
            case = cases[q] = dict(trace_sha256=state['trace'], pmid=k, family=sorted(family[k]),
                visible_documents=[bibliography(d) for d in state['docs'].values()],
                other_family_windows=sorted(r for r in visible if q != r and family[k] & visible[r]),
                base_emap=emap, base_headers=block.count(header(doc)), prior_overlap=entry['prior_overlap'],
                repeated_base_lines=[sid for sid,v in state['spans'].items() if norm(v['text']) in old_lines],
                trials=state['trials'], registered=state['registered'], **sample)
            for arm, x in case['actions'].items():
                body, mapping = render(state,cfg,x)
                payload = digest(canonical(body))
                ident = digest((salt + payload).encode())[:24]
                assert ident not in requests and list(mapping.values())[:len(emap)] == list(emap.values())
                requests[ident] = body
                if x is None:
                    assert body == base and mapping == emap
                    x = case['actions'][arm] = dict(cost=cost, chars=0, units=0)
                else:
                    new = f'E{len(emap)+1}'
                    assert mapping[new] == x['sid'] and x['paper'] == k and x['sid'] not in emap.values()
                    assert doc['abstract'][x['start']:x['end']] == x['text']
                    insert = '\n' + header(doc) + f"\n  [{new}] " + x['text']
                    restored = deepcopy(body)
                    rendered = restored['messages'][1]['content']
                    assert rendered.count(insert) == 1
                    restored['messages'][1]['content'] = rendered.replace(insert,'')
                    seq = restored['response_format']['json_schema']['schema']['properties']['sentences']
                    assert seq['items']['properties']['evidence']['items']['enum'].pop() == new
                    assert restored == base and x['cost']['prompt_tokens'] - cost['prompt_tokens'] <= 256
                    x.update(eid=new, line_sha256=digest(x['text'].encode()),
                             other_exposures=exposures.get(norm(x['text']),[]),
                             repeated_in_previous=norm(x['text']) in old_lines)
                    assert all(r != q for r,_ in x['other_exposures'])
                    texts.add(norm(x['text']))
                x.update(id=ident, body_sha256=payload, lines=int(arm!='STOP'),
                         header_count=body['messages'][1]['content'].count(header(doc)),
                         delta={j:v-cost[j] for j,v in x['cost'].items()})
            old_lines.update(texts)
            break
    assert len(requests) == 3 * len(cases) <= 18
    panel = dict(salt=salt, tokenizer=tool, excluded_prior=sorted(prior),
                 ledger=ledger, cases=cases, counts=dict(Counter(r['status'] for r in ledger.values())),
                 report_counts=dict(Counter(v for r in ledger.values() for v in r['reports'].values())))
    # Salted body digests shuffle requests without changing schema insertion order.
    rows = ''.join(json.dumps(dict(id=i,body=requests[i]),ensure_ascii=False,separators=(',',':'))+'\n'
                   for i in sorted(requests))
    return {'panel.json':json.dumps(panel,ensure_ascii=False,indent=2)+'\n','requests.jsonl':rows}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args()
    salt = json.loads((HERE/'panel.json').read_text())['salt'] if args.check else token_hex(16)
    for name, data in prepare(args.root, salt).items():
        path = HERE/name
        if args.check:
            if path.read_bytes() != data.encode():
                raise ValueError('Changed '+name)
        else:
            with path.open('x') as f:
                f.write(data)
        print(name, digest(data.encode()))
