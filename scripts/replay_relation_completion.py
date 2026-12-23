"""Verify four P1 decoded prefixes and stop before any new completion. No HTTP transport."""
import argparse
from copy import deepcopy
from dataclasses import dataclass
import json
from types import SimpleNamespace

from jsonschema import Draft202012Validator

from medharness import _writer_contract as p, comparison_completion, full_writer, relation_completion
from scripts import replay_relation_witnesses as original
from scripts.replay_relation_witnesses import checked, digest, parse, HOME, OPTIONS


# Hash the uniquely reconstructed JSON object with its recorded field order, not response bytes.
DECODED = (
    'bce3301a4050e9460688ada93ba92633ea0800ed879741215e08df0b5ddef04c',
    '51f885cc5d300cc03779dc2f94e7731ed2b8618d73deeb2d1e8f42a758574ea5',
    '25416ba645d07a73a70d0500d537594c5f4322a4f85589ad5917b4ff3d69f47b',
    'a1637eece58339a460e09cd0be1d787713467c3e077e1957d236a2b464be07ad',
)
A4 = ('W17_EXT_07', 'b9be5c6333e8bafc675b2fce78068cf7e1fe5d12bab7d5e73f6b760625830d65',
      '9e265bf7d5727bd86fb35e1ca391385938c9c2c44b025cf86d9bad6ae4910365')


def _ordered(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


@dataclass(frozen=True)
class Prefix:
    """A local logical replay. No historical raw response, token sequence or new usage claimed."""
    write: bytes
    decoded: bytes
    prompt: int
    completion: int
    seconds: float
    old_complete: str

    def replay(self, tag, raw):
        p.require(tag == 'write' and raw == self.write, 'first request drift')
        # The pinned write event sets valid only after checking stop, schema and usage.
        return dict(value=parse(self.decoded), finish='stop', prompt=self.prompt, completion=self.completion)


def recover(state, event, summary, prior_complete, expected_object):
    """Deliberately fail on missing or ambiguous lineage. Never infer cards from expanded spans."""
    payload, aliases, excluded = full_writer.project(state)
    p.require(event['stage'] == 'full_writer_write' and event['valid'] is True
              and summary['order'] == OPTIONS['order'] and summary['revision'] == OPTIONS['revision']
              and summary['original'] == state.answer and summary['prior_evidence'] == state.evidence
              and summary['aliases'] == aliases and summary['excluded_positions'] == excluded, 'wrong lineage')
    wire = original.capture(state)
    p.require(digest(wire) == event['request_sha256'], 'write hash drift')
    usage = event['usage']
    p.require(usage['model'] == p.QWEN and 0 < usage['prompt'] <= 32768 - p.CAP['write']
              and 0 < usage['completion'] <= p.CAP['write'] and usage['seconds'] >= 0, 'bad prefix usage')
    sentences = []
    for order, uses, row in zip(summary['field_order'], summary['uses'], summary['first_draft'], strict=True):
        p.require(order == ['uses', 'text'], 'bad first field order')
        values = dict(text=row['text'], uses=uses)
        sentences.append({key: values[key] for key in order})
    draft = dict(sentences=sentences)
    p.require(digest(_ordered(draft)) == expected_object, 'decoded prefix drift')
    Draft202012Validator(p.schema(payload, 'B')).validate(draft)
    rows = full_writer.expand(payload, draft)
    restored = [dict(text=r['text'], spans=[aliases[k] for k in r['source_ids']]) for r in rows]
    p.require(restored == summary['first_draft'], 'first text or path drift')
    body = comparison_completion.request(state.question, payload['sources'], rows, explicit=True)
    p.require(digest(p.wire('write', *body)) == prior_complete, 'complete request drift')
    return Prefix(wire, _ordered(draft), usage['prompt'], usage['completion'], usage['seconds'], prior_complete)


def prefixes():
    # Check file pins before selecting fields. Read the guarded A1 suffix, never the displaced old Writer.
    s, pins = next(original.checkpoints())
    events = parse(checked(HOME / 'scope-A1-proof-b-01/actual.json',
                           '61605383f2a819e969c59825a429f3ef50ab657d31a0c23e70e05b46927f9abd'))['events']
    yield s, recover(s, events[-5], events[-1], pins['complete'], DECODED[0])
    for (qid, lock, trace), pin in zip((*original.SETTLED, A4), DECODED[1:], strict=True):
        root = HOME / 'audit-five-01' / qid / 'handoff'
        metadata = parse(checked(root / 'settled.lock', lock))
        p.require(metadata['qid'] == qid and metadata['trace'] == trace and not metadata['errors'], 'bad lock')
        t = parse(checked(root / (qid + '.json'), trace))
        p.require(t['qid'] == qid, 'wrong path')
        events = t['events']
        s, pins = original._extract(t, events)
        yield s, recover(s, events[-5], events[-1], pins['complete'], pin)


def capture(state, prefix, enabled):
    tags = []

    def stop(tag, raw):
        tags.append(tag)
        if tags == ['write']:
            return prefix.replay(tag, raw)
        p.require(tags == ['write', 'complete'], 'wrong boundary')
        raise original.Boundary(raw)

    config = dict(OPTIONS, relation_completion=enabled)
    try:
        full_writer.deliver(SimpleNamespace(cfg=dict(full_writer=config)), deepcopy(state), backend=stop)
    except original.Boundary as boundary:
        return boundary.args[0]
    raise ValueError('did not reach completion')


def inspect(state, prefix, grammar=None):
    control = capture(state, prefix, False)
    revised = capture(state, prefix, True)
    p.require(digest(control) == prefix.old_complete, 'control drift')
    payload, aliases, _ = full_writer.project(state)
    decoded = parse(prefix.decoded)
    rows = full_writer.expand(payload, decoded)
    uses = [r['uses'] for r in decoded['sentences']]
    offer = relation_completion.offer(state, payload, aliases, uses, rows)
    p.require(bool(offer) == (control != revised), 'activation drift')
    result = dict(qid=state.qid, write=digest(prefix.write), decoded=digest(prefix.decoded),
                  prefix_usage=[prefix.prompt, prefix.completion, prefix.seconds], positions=len(rows),
                  control=digest(control), candidate=digest(revised), active=bool(offer))
    if offer:
        i = offer['position'] - 1
        result['target'] = offer['position']
        result['existing'] = rows[i]['source_ids']
        result['sides'] = [dict(x, uses=uses[x['position'] - 1], span=aliases[x['result']])
                           for x in offer['sides']]
        p.require(p.wire('write', *relation_completion.request(payload, rows, offer)) == revised,
                  'request reconstruction drift')
    if grammar:
        result['prompt_tokens'] = [grammar(raw) for raw in (control, revised)]
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--grammar', action='store_true')
    grammar = original.cpu_grammar() if parser.parse_args().grammar else None
    rows = [inspect(state, prefix, grammar) for state, prefix in prefixes()]
    for row in rows:
        print(p.line(row))
    active = sum(x['active'] for x in rows)
    print(p.line(dict(active=active, max_calls=3 * active, max_reserved=sum(original.CAPS[1:]) * active,
                      actual_calls=0)))
