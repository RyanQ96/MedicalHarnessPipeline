"""Post-selection parity check: execute only pinned formatting code, not the harness or client."""
import ast
import copy
import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

from prepare import HERE, ROOT, VERSION, canonical, digest, first_rounds, prompts, validate


def formatter(module, name, end, value):
    source = subprocess.check_output(['git', 'show', f'{VERSION}:medharness/{module}.py'], cwd=ROOT)
    node, = [f for f in ast.walk(ast.parse(source)) if isinstance(f, ast.FunctionDef) and f.name == name]
    if end:
        idx = next(i for i,s in enumerate(node.body) if ast.unparse(s).startswith(end))
        node.body = node.body[:idx] + [ast.Return(ast.parse(value, mode='eval').body)]
    # No imports, I/O, chat invocation or client construction. Inactive branches are unreachable here.
    scope = dict(copy=copy, prompts=prompts, time=NS(time=lambda: 0.0))
    tree = ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))
    exec(compile(tree, '<pinned W11 formatter>', 'exec'), scope)
    return scope[name]


def verify(root):
    cfg = validate(root)
    block = formatter('pipeline', 'evidence_block', None, None)
    messages = formatter('pipeline', 'compose', 'out, usage = self.llm.chat', '(msgs, schema, cfg.get("max_tokens", 1500))')
    payload = formatter('llm', 'chat', 'data, t0 = ', 'body')
    client_settings = NS(model=cfg['llm']['model'], seed=cfg['llm']['seed'], temperature=cfg['llm']['temperature'],
                         thinking=False, reasoning_effort=None)
    cases = json.loads((HERE/'panel.json').read_text())['cases']
    rows = [json.loads(line) for line in (HERE/'requests.jsonl').read_text().splitlines()]
    requests = {r['id']:r['body'] for r in rows}
    assert len(requests) == len(rows) == 3*len(cases) and all(set(r)=={'id','body'} for r in rows)
    for q, s in first_rounds(root):
        if q not in cases:
            continue
        c = cases[q]
        state = NS(**s, rounds=[0], evidence=list(s['spans']),
                   events=[dict(stage='select', trials=s['trials'], trial_blocks=s['registered'])])
        for arm, x in c['actions'].items():
            def evidence(st):
                lines, emap = block(None,st)
                assert emap == c['base_emap']
                if arm != 'STOP':
                    doc = st.docs[c['pmid']]
                    line = doc['abstract'][x['start']:x['end']]
                    assert line == x['text'] and x['sid'] not in st.evidence and line not in lines
                    # Format an independent one-line block, with the index offset by the preserved prefix.
                    extra = NS(spans={x['sid']:dict(key=doc['key'], view='abstract', text=line)},
                               evidence=[x['sid']], docs=st.docs)
                    item = block(None,extra)[0].replace('  [E1] ', f'  [E{len(emap)+1}] ')
                    lines += '\n' + item
                    emap[f'E{len(emap)+1}'] = x['sid']
                return lines, emap
            args = messages(NS(cfg=cfg,evidence_block=evidence),state)
            expected = payload(client_settings, *args)
            body = requests.pop(x['id'])
            assert json.dumps(body) == json.dumps(expected)
            assert digest(canonical(body)) == x['body_sha256']
            assert re.findall(r'^  \[(E\d+)\]', body['messages'][1]['content'],re.M) == list(evidence(state)[1])
    assert not requests
    print('W11 formatting parity:', len(rows), 'requests, including', len(cases), 'unmodified STOP inputs')


if __name__ == '__main__':
    verify(Path(sys.argv[1]))
