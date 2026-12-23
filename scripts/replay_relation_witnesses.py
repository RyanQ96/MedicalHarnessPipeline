"""Read only three settled generation snapshots. Stop at the Writer backend, before any POST."""
import argparse
from copy import deepcopy
from importlib.metadata import distribution, version
from itertools import combinations
from math import prod
import json
import os
from pathlib import Path
import runpy
from types import SimpleNamespace

from experiments.outcome_map.dev_a_inputs import MODELS, checked, digest, parse
from medharness import _writer_contract as p, full_writer, relation_witnesses as rw
from medharness.pipeline import State

HOME = Path.home() / 'MedHarnessCompute'
OPTIONS = dict(enabled=True, order='uses_first', revision='preserve_explicit')
PHASES = ('write', 'complete', 'local', 'whole')
CAPS = (p.CAP['write'], p.CAP['write'], p.CAP['local'], p.CAP['whole'])
SETTLED = (
    ('W16_EXT_03', '810d790b41db9f7647eb30527ee20df43b016e4a101050f2c9cbf605662b7971',
     'be069ee0c4fc6b47c3a299e8febc1a2391d3714eeed9fbc7bc3b8e90ae8ecd58'),
    ('W14_EXT_11', '1fe5f26cfb7b38081a30b0b6555e8a58e4eed7c9dc60cd6ac39a938f509040e9',
     '097308a5cf37f2baa9da6ffbcd579434be7e108dae84450d37446cf66f642ee8'),
)


def _extract(t, events):
    stages = ['full_writer_' + tag for tag in PHASES] + ['full_writer']
    p.require([e['stage'] for e in events[-5:]] == stages, 'unexpected tail')
    summary = events[-1]
    p.require(summary['revision'] == OPTIONS['revision'] and summary['order'] == OPTIONS['order'],
              'not P1')
    # The terminal answer, support decisions and prior draft are not Writer inputs.
    pre = events[:-5]
    p.require(sum(e['stage'] == 'scope_pool' for e in pre) == 1, 'unexpected pool')
    state = State(t['qid'], t['question'], docs=t['docs'], spans=t['spans'],
                  answer=summary['original'], evidence=summary['prior_evidence'],
                  events=[e for e in pre if e['stage'] in ('study_map', 'scope_pool')])
    return state, dict(zip(PHASES, [e['request_sha256'] for e in events[-5:-1]]))


def checkpoints():
    root = HOME / 'scope-A1-proof-b-01'
    intake = parse(checked(root / 'intake.lock', '1d323fdde1ad2dd0b89597191eebd4277e480dc8d596ce84ce004a42a534d489'))
    results = parse(checked(root / 'results.lock', '2324d2f6899d4faea8444050ef98cbbd89e6350a2d451a3b7087a47dc72032a6'))
    p.require(intake['trace'] == 'ef2e86dfcd24a4a62af990fa8ef2af75c25dcd5a97f5c68e37416758e433a937'
              and intake['head'] == '45c37775ff67e7106a1e5aa7a9fae003df43a37f', 'A1 prefix')
    trace = parse(checked(HOME / 'e2e-24554/data/proof-b/run/traces/W12_EXT_01.json', intake['trace']))
    tail = parse(checked(root / 'actual.json', results['actual']))['events']
    split, = [i for i, e in enumerate(trace['events']) if e['stage'] == 'scope_pick']
    p.require(trace['qid'] == 'W12_EXT_01' and tail[0]['stage'] == 'scope_pick', 'A1 splice')
    yield _extract(trace, trace['events'][:split] + tail)
    for qid, lock, pin in SETTLED:
        root = HOME / 'audit-five-01' / qid / 'handoff'
        settled = parse(checked(root / 'settled.lock', lock))
        p.require(settled['qid'] == qid and settled['trace'] == pin and not settled['errors'], 'unsettled')
        trace = parse(checked(root / (qid + '.json'), pin))
        p.require(trace['qid'] == qid, 'wrong trace')
        yield _extract(trace, trace['events'])


class Boundary(Exception):
    pass


def capture(state, **kwargs):
    def intercept(tag, raw):
        p.require(tag == 'write', 'unexpected phase')
        raise Boundary(raw)

    try:
        full_writer.deliver(SimpleNamespace(cfg=dict(full_writer=dict(OPTIONS, **kwargs))),
                            deepcopy(state), backend=intercept)
    except Boundary as exc:
        return exc.args[0]
    raise ValueError('no request captured')


def triples(sides):
    return [list(keys) for keys in combinations(sides, 3) if rw.distinct(keys, sides)]


def inspect(state, pins, grammar=None):
    control = capture(state)
    candidate = capture(state, relation_witnesses=True)
    p.require(digest(control) == pins['write'] and control == capture(state, relation_witnesses=False),
              'control drift')
    data, aliases, excluded = full_writer.project(state)
    old, new = (parse(parse(raw)['messages'][1]['content']) for raw in (control, candidate))
    options, identities = rw.index(state, data, aliases)
    active = bool(triples(identities))
    p.require(active == (candidate != control), 'activation drift')
    if active:
        p.require(new.pop('witness_options') == list(options), 'wrong addresses')
    p.require(old == new == data, 'changed cards, question or excerpts')
    # Counterfactual address counts only. No alternate request, no verdicts.
    unregistered = {side['report']: ids for _, side, ids, _ in rw.nominations(state, data, aliases)}
    papers = list(dict.fromkeys(state.spans[aliases[c['source_ids'][0]]]['key'] for c in data['cards']))
    paths = {c['id']: c['source_ids'] for c in data['cards']}
    for side in options.values():
        pointer = side['result']
        p.require(pointer in paths[side['card']] and
                  state.spans[aliases[pointer]]['key'] == side['report'], 'side outside card')
    choices = {k: [w['result'] for w in options.values() if w['report'] == k] for k in identities}
    groups = triples(identities)
    audit = dict(qid=state.qid, original=pins, first=digest(candidate), changed=active,
                 inputs=digest(p.line(state.to_json()).encode()), cards=len(data['cards']),
                 excerpts=len(aliases), excluded=excluded, papers=papers,
                 without_registry=triples(unregistered), with_registry=groups,
                 triples_by_card_pointer=sum(prod(len(choices[k]) for k in keys) for keys in groups),
                 triples_by_line=sum(prod(len(set(choices[k])) for k in keys) for keys in groups),
                 options={k: aliases[v['result']] for k, v in options.items()},
                 delta_bytes=len(candidate) - len(control))
    if grammar:
        audit['prompt_tokens'] = [grammar(raw) for raw in (control, candidate)]
    return audit


def cpu_grammar():
    p.require(os.environ.get('CUDA_VISIBLE_DEVICES') == '' and os.environ.get('HF_HUB_OFFLINE') == '1',
              'CPU, offline only')
    from experiments.outcome_map.check_grammar import VALIDATOR, compiler
    from transformers import AutoTokenizer

    pkg = distribution('sglang')
    path = pkg.locate_file('sglang/srt/constrained/json_schema_validation.py')
    checked(path, VALIDATOR)
    validate = runpy.run_path(str(path))['validate_xgrammar_json_schema']
    qwen = compiler('qwen')
    tokenizer = AutoTokenizer.from_pretrained(str(MODELS / 'qwen'), local_files_only=True, trust_remote_code=False)
    print('SGLang', pkg.version, 'XGrammar', version('xgrammar'))

    def compile_schema(schema):
        validate(schema)
        encoded = json.dumps(schema, ensure_ascii=False, separators=(',', ':'))
        grammar = qwen.compile_json_schema(schema=encoded, any_whitespace=False, max_whitespace_cnt=None)
        p.require(grammar is not None, 'no grammar')
        return grammar

    _synthetic_grammar(compile_schema)

    def check(raw):
        body = parse(raw)
        compile_schema(body['response_format']['json_schema']['schema'])
        tokens = tokenizer.apply_chat_template(body['messages'], tokenize=True, return_dict=False,
                                               add_generation_prompt=True, **body['chat_template_kwargs'])
        p.require(len(tokens) + body['max_tokens'] <= 32768, 'prompt over budget')
        return len(tokens)
    return check


def _synthetic_grammar(compile_schema):
    import xgrammar as xgr

    # Use only invented addresses for accepted-string tests. No real answers.
    keys = ('Spring', 'Summer', 'Autumn')
    cards = [dict(id=key) for key in keys]
    options = {key + ':line': dict(report=key) for key in keys}
    _, _, schema = rw.request(dict(cards=cards), options, {k: {k} for k in keys})
    grammar = compile_schema(schema)
    atom = dict(uses=[keys[0]], text='The creek rose.')
    relation = dict(witnesses=list(options), outcome='Depth', text='All three creeks rose.')
    for rows, valid in (([atom], True), ([relation], True), ([relation, atom], True),
                        ([dict(atom, uses=list(keys))], False)):
        matcher = xgr.GrammarMatcher(grammar, terminate_without_stop_token=True)
        accepted = matcher.accept_string(json.dumps(dict(sentences=rows))) and matcher.is_terminated()
        p.require(accepted == valid, 'synthetic grammar mismatch')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--grammar', action='store_true', help='compile with installed CPU XGrammar and count prompts')
    grammar = cpu_grammar() if parser.parse_args().grammar else None
    rows = [inspect(state, pins, grammar) for state, pins in checkpoints()]
    changed = sum(r['changed'] for r in rows)
    for row in rows:
        print(p.line(row))
    print(p.line(dict(changed=changed, max_new_calls=changed * len(PHASES),
                      max_reserved=changed * sum(CAPS), actual_calls=0)))
