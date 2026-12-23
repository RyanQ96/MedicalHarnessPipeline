"""CPU preflight and callback-only inline Writer for one fixed, already-run control.

The historical Dev A inputs are a separate projection regression. No input loader
reads a Writer reply file. No baseline transport, permission handling or network CLI.
"""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

from medharness import _writer_contract as wire, export, full_writer
from medharness._writer_contract import require
from medharness.pipeline import State
from .outcome_map import dev_a_inputs as src


ROOT = Path(__file__).resolve().parents[1]
PROOF = Path.home() / 'MedHarnessCompute/e2e-24554/data/proof-b/run'
TRACE = 'ef2e86dfcd24a4a62af990fa8ef2af75c25dcd5a97f5c68e37416758e433a937'
MANIFEST = '6fb2da081f9f392e987a8aaf759f44997b9cdaeb048e1c2a752fdaeaeba9f821'
TOKENIZER = '5f9e4d4901a92b997e463c1f46055088b6cca5ca61a6522d1b9f64c4bb81cb42'
CONTROL = {
    'write': '872163fe56a870b2245c2884233cd00de0a5f05e98308fce3023f0b20a5fa468',
    'complete': 'f177a50c4c468f02084bd8ac345966adfdce25b86917fdc6f5ffb963f40e604b',
    'local': '39055e27f0e837fdc1618175c0a86765c440f8f1df7c9efbabc44c3a709f3ee1',
    'whole': 'c035d90a4d0d05862d4a76880d2f22c8b04aeec03336091e26d1ff43d189805d',
}
OPTIONS = dict(enabled=True, order='uses_first', revision='preserve_explicit', outcome_map='off')
CODE = ('experiments/inline_cards.py', 'experiments/outcome_map/dev_a_inputs.py',
        'experiments/outcome_map/outcome_bridge.py', 'medharness/full_writer.py',
        'medharness/_writer_contract.py', 'medharness/comparison_completion.py',
        'medharness/pipeline.py', 'medharness/export.py', 'medharness/grounding.py')


def _state(trace, original, evidence):
    # Construct from the pre-Writer checkpoint only. Never pass an earlier run's events.
    state = State(trace['qid'], trace['question'], answer=original, evidence=evidence,
                  spans=trace['spans'], docs=trace['docs'])
    require(not export.verbatim_issues(state), 'non-verbatim upstream')
    return state


def _restore(trace, cfg):
    require(cfg['full_writer'] == OPTIONS, 'not the frozen P1 control')
    events = [e for e in trace['events'] if e['stage'].startswith('full_writer')]
    require([e['stage'] for e in events] == ['full_writer_' + t for t in CONTROL] + ['full_writer'],
            'unexpected control stages')
    for event, expected in zip(events, CONTROL.values()):
        require(event['valid'] is True and event['request_sha256'] == expected, 'control hash mismatch')
    prior = events[-1]
    require(prior['order'] == OPTIONS['order'] and prior['revision'] == OPTIONS['revision']
            and prior['attempts'] == len(CONTROL), 'different control')
    return _state(trace, prior['original'], prior['prior_evidence'])


def _proof():
    cfg = src.parse(src.checked(PROOF / 'manifest.json', MANIFEST))['config']
    trace = src.parse(src.checked(PROOF / 'traces/W12_EXT_01.json', TRACE))
    return _restore(trace, cfg), (cfg['team_id'], cfg['submission_id'], cfg['export']['citation_field'])


def _deliver(state, option, backend):
    require(callable(backend), 'external backend required')
    s = deepcopy(state)
    full_writer.deliver(SimpleNamespace(cfg={'full_writer': option}), s, backend=backend)
    return s


class _FirstWire(Exception):
    """Stop at the callback boundary without supplying any model output."""


def _first(state, option):
    def capture(tag, raw):
        require(tag == 'write', 'wrong initial stage')
        raise _FirstWire(raw)

    try:
        _deliver(state, option, capture)
    except _FirstWire as first:
        return first.args[0]
    raise ValueError('missing Writer boundary')


def compare(control, inline):
    """Reverse the display projection independently, including repeated edges across cards."""
    c, i = src.parse(control), src.parse(inline)
    flat, view = [src.parse(x['messages'][1]['content']) for x in (c, i)]
    require(set(view) == {'question', 'cards'} and view['question'] == flat['question']
            and len(view['cards']) == len(flat['cards']), 'question or card count drift')
    seen = set()
    edges = 0
    for old, card in zip(flat['cards'], view['cards']):
        require(set(card) == {'id', 'report', 'excerpts', 'text'} and
                (card['id'], card['text']) == (old['id'], old['text']), 'card drift')
        require([part['source_id'] for part in card['excerpts']] == old['source_ids'], 'path drift')
        for part in card['excerpts']:
            sid = part['source_id']
            require(set(card['report']) == {'record_id', 'title', 'year'}
                    and set(part) == {'source_id', 'view', 'section', 'text'}, 'invalid excerpt fields')
            row = dict(card['report'], **{k: part[k] for k in ('view', 'section', 'text')})
            require(wire.line(row) == wire.line(flat['sources'][sid]), 'source drift')
            seen.add(sid)
            edges += 1
    require(seen == flat['sources'].keys(), 'source coverage drift')
    i['messages'][1]['content'] = c['messages'][1]['content']
    require(json.dumps(i, ensure_ascii=False, separators=(',', ':')).encode() == control,
            'non-display wire drift')
    return dict(cards=len(view['cards']), sources=len(seen), edges=edges)


def _inspect(state, expected, tokenizer):
    control = _first(state, OPTIONS)
    require(src.digest(control) == expected and
            _first(state, dict(OPTIONS, inline_card_evidence=False)) == control, 'baseline drift')
    inline = _first(state, dict(OPTIONS, inline_card_evidence=True))
    counts = compare(control, inline)

    def measure(raw):
        content = src.parse(raw)['messages'][1]['content']
        return dict(sha256=src.digest(raw), wire_bytes=len(raw),
                    user_tokens=len(tokenizer.encode(content, add_special_tokens=False).ids))

    return dict(**counts, C=measure(control), I=measure(inline))


def _tokenizer():
    from tokenizers import Tokenizer
    return Tokenizer.from_buffer(src.checked(src.MODELS / 'qwen/tokenizer.json', TOKENIZER))


def dev_a_regression():
    """Six historical Writer *inputs* only. The only per-call files opened are write requests."""
    files = src.parse(src.checked(src.UP / 'original.lock', src.ORIGINAL))
    results = src.parse(src.checked(src.P1 / 'results.lock', src.RESULTS))
    questions = src.checked(src.UP / 'questions.jsonl', src.QUESTIONS).splitlines()
    require(len(questions) == 6 and results['version'] == 'P1', 'unexpected panel')
    tokenizer, rows = _tokenizer(), []
    for index, raw in enumerate(questions, 1):
        q = src.parse(raw)
        name = f"run/traces/{q['info_need_id']}.json"
        trace = src.parse(src.checked(src.UP / 'original' / name, files[name]))
        require(trace['qid'] == q['info_need_id'] and trace['question'] == q['info_need'],
                'wrong upstream')
        state = _state(trace, trace['answer'], trace['evidence'])
        label = f'{index}.shared.write'
        pin = results['records'][str(index)]['calls'][label]['request']
        request = src.checked(src.P1 / 'items' / str(index) / 'calls' / (label + '.request'), pin)
        require(request == _first(state, OPTIONS), 'historical request drift')
        rows.append(dict(index=index, trace=files[name], **_inspect(state, pin, tokenizer)))
    return rows


def _prepare():
    state, render = _proof()
    plan = dict(trace=TRACE, manifest=MANIFEST, tokenizer=TOKENIZER,
                code={name: src.digest((ROOT / name).read_bytes()) for name in CODE},
                control_sha256=CONTROL, pair=_inspect(state, CONTROL['write'], _tokenizer()),
                candidate_caps=dict(write=wire.CAP['write'], complete=wire.CAP['write'],
                                    local=wire.CAP['local'], whole=wire.CAP['whole']))
    return state, render, plan, src.digest(wire.line(plan).encode())


def preflight():
    _, _, plan, pin = _prepare()
    return dict(plan_sha256=pin, plan=plan)


def candidate(*, expected_plan, backend):
    """Only I may reach this callback. External supervisor owns permission and fresh receipts."""
    state, render, plan, pin = _prepare()
    require(expected_plan == pin and callable(backend), 'plan mismatch or missing backend')
    calls = []

    def guarded(tag, raw):
        require(len(calls) < len(CONTROL) and tag == tuple(CONTROL)[len(calls)], 'unexpected call')
        if not calls:
            require(src.digest(raw) == plan['pair']['I']['sha256'], 'inline request drift')
        calls.append(tag)
        return backend(tag, raw)

    s = _deliver(state, dict(OPTIONS, inline_card_evidence=True), guarded)
    # deliver() handles bad model output via P1 fallback. A runner-side refusal
    # before the callback is different and must not masquerade as an evaluated pair.
    event = s.events[-1]
    require(calls and len(calls) == event['attempts'], 'candidate request refused')
    require(not export.verbatim_issues(s), 'invalid export')
    row = export.render(s, *render)
    return dict(plan_sha256=pin, stages=calls, events=s.events, bindings=s.answer,
                cost=s.cost(), fallback=event['fallback'], reason=event['reason'], delivered=row)


if __name__ == '__main__':
    print(wire.line(dict(proof=preflight(), historical_inputs=dev_a_regression())))
