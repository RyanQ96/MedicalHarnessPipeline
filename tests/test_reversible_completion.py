"""Run directly with python3 -IBS. Only fictional sorting machines and scripted replies."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch


def deny_sockets(event, args):
    if event.startswith('socket.'):
        raise AssertionError(event)


if __name__ == '__main__':
    os.environ.update(CUDA_VISIBLE_DEVICES='', HIP_VISIBLE_DEVICES='', ROCR_VISIBLE_DEVICES='')
    sys.addaudithook(deny_sockets)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from medharness import full_writer
from medharness import _writer_contract as protocol


class Validator:
    """The small JSON schema subset used by these four scripted calls."""
    def __init__(self, schema):
        self.schema = schema

    def is_valid(self, value):
        s = self.schema
        kind = s['type']
        if kind == 'object':
            return (type(value) is dict and value.keys() == set(s['required'])
                    and all(Validator(s['properties'][k]).is_valid(v) for k, v in value.items()))
        if kind == 'array':
            return (type(value) is list and s.get('minItems', 0) <= len(value) <= s.get('maxItems', len(value))
                    and all(Validator(s['items']).is_valid(v) for v in value))
        if kind == 'string':
            return (type(value) is str and len(value) >= s.get('minLength', 0)
                    and value in s.get('enum', [value]))
        return type(value) is {'integer': int, 'boolean': bool}[kind]


W1 = 'At hour 3, amber sorted 20% more tiles than blue.'
BAD = W1[:-1] + ' (95% CI 14% to 26%).'
GOOD = W1[:-1] + ' (95% CI 16% to 24%).'
SECOND = 'Green sorted 8 tiles.'
USE = ['U1', 'U2']


def config(**options):
    writer = dict(enabled=True, order='uses_first', revision='preserve_explicit', relation_completion=True)
    writer.update(options)
    return dict(full_writer=writer, study_binding=dict(question_conditioned=True))


def fixture():
    texts = [GOOD, 'Amber and blue sorted square tiles.', SECOND + ' The spare counter read 14 and 26.']
    spans = {f'loom#{i}': dict(id=f'loom#{i}', key='loom', text=t, view='abstract', section='Tiles')
             for i, t in enumerate(texts)}
    state = SimpleNamespace(
        question='How did the tile sorters compare?', events=[], spans=spans, evidence=['loom#2'],
        docs={'loom': dict(key='loom', pmid='loom', title='Tile workshop', year='')},
        answer=[dict(text=s['text'], spans=[k]) for k, s in spans.items()])
    state.log = lambda stage, start, usage=None, **kw: state.events.append(dict(stage=stage, **kw))
    return state


def deliver(text=BAD, *, cfg=None, first=W1, uses=USE, second=True, veto=(), reject=(),
            safe=True, fail=None, override=None):
    state = fixture()
    draft = [dict(uses=uses, text=first)]
    complete = dict(sentence1=text)
    if second:
        draft.append(dict(uses=['U3'], text=SECOND))
        complete['sentence2'] = SECOND
    calls = {}

    def backend(tag, raw):
        assert tag not in calls
        calls[tag] = raw
        if tag == fail:
            raise OSError('scripted failure')
        if override and tag in override:
            reply = override[tag]
        elif tag == 'write':
            reply = dict(sentences=draft)
        elif tag == 'complete':
            reply = complete
        elif tag == 'local':
            cases = body(raw)['cases']
            reply = dict(sentences=[dict(index=c['index'], supported=c['index'] not in veto, defect='')
                                    for c in cases])
        else:
            assert tag == 'whole'
            reply = dict(reject=list(reject), residual_safe=safe, defect='')
        return dict(prompt=12, completion=5, finish='stop', value=reply)

    stubs = dict(tantivy=ModuleType('tantivy'), jsonschema=SimpleNamespace(Draft202012Validator=Validator))
    with patch.dict(sys.modules, stubs):
        full_writer.deliver(SimpleNamespace(cfg=cfg or config(reversible_completion=True)), state, backend=backend)
    return state, state.events[-1], calls


def body(raw):
    return json.loads(json.loads(raw)['messages'][1]['content'])


def digests(calls):
    return [hashlib.sha256(raw).hexdigest() for raw in calls.values()]

# Captured from unmodified 5bbfd79 with the same fixture and scripted backend.
PREFIX = ['6567042ae68c2be02bd7589f66ef92c380cb85db84c5ae8c5bfe63998bfe9cdf',
          '0e13f932cb02e17fe87035bf9e1def383146093095b3f96e1ccc5b533941ddbb']
FILTERED = PREFIX + ['91980a0a1c50de3a6c2766a3ca60c6f37883226d3bd3fd4dc3afe0dbb6a1bb87',
                     'eb6f52a2964df47cf0aa41f2fe45e2303bdde6301b5f7aa19bb06ce13be8daf8']
SUPPORTED = PREFIX + ['c7b8980bd3aa6c37bc4cdbec4f7c8a2775f30b55850a7b522dfb7b4b72b78c79',
                      '85aa4ac099adaa506617d7e296cd163345fa696b44611d28d433db9b4f525082']
KEY = 'reversible_completion'


class Delivery(unittest.TestCase):
    def test_off_and_non_boolean(self):
        for cfg in (config(), config(reversible_completion=False), config(reversible_completion=1)):
            state, event, calls = deliver(cfg=cfg)
            self.assertEqual(digests(calls), FILTERED)
            self.assertNotIn(KEY, event)
            self.assertEqual(event['flags'], [['unlocated_number'], []])
            self.assertEqual([r['text'] for r in state.answer], [SECOND])

    def test_supported_completion_and_no_post_vote_rescue(self):
        for veto in ((), (1,)):
            state, event, calls = deliver(GOOD, veto=veto)
            self.assertEqual(calls, deliver(GOOD, veto=veto, cfg=config())[2])
            self.assertEqual(event[KEY]['proposed'], [])
            self.assertEqual(event['candidate'][0]['text'], GOOD)
            if not veto:
                self.assertEqual(digests(calls), SUPPORTED)
                self.assertEqual(state.answer[0]['text'], GOOD)
            else:
                self.assertEqual(event['final_indices'], [2])

    def test_original_position_and_path_reach_both_votes(self):
        state, event, calls = deliver()
        self.assertEqual(list(calls), ['write', 'complete', 'local', 'whole'])
        self.assertEqual(digests(calls)[:2], PREFIX)
        audit = event[KEY]
        self.assertEqual(audit['proposed'], [1])
        self.assertEqual(audit['rolled_back'], [1])
        self.assertEqual(audit['positions'][0]['missing'], ['14', '26'])
        self.assertEqual(audit['positions'][0]['outcome'], 'delivered')
        self.assertEqual(audit['w2'][0], dict(text=BAD, spans=['loom#0', 'loom#1']))
        self.assertEqual(state.answer, event['candidate'])
        self.assertEqual(state.answer, event['first_draft'])
        self.assertEqual(state.evidence, ['loom#2', 'loom#0', 'loom#1'])
        self.assertEqual(event['flags'], [[], []])
        local, whole = body(calls['local'])['cases'], body(calls['whole'])['answer']
        self.assertEqual(local[::-1], whole)
        self.assertEqual([x['index'] for x in whole], [1, 2])
        self.assertEqual(whole[0]['text'], W1)
        self.assertEqual(set(whole[0]['excerpts']), {'S2', 'S3'})

    def test_only_second_position_rolls_back(self):
        changed = SECOND[:-1] + ' (SD 2).'
        reply = dict(complete=dict(sentence1=GOOD, sentence2=changed))
        state, event, calls = deliver(override=reply)
        self.assertEqual(event[KEY]['rolled_back'], [2])
        self.assertEqual([x['text'] for x in state.answer], [GOOD, SECOND])
        self.assertEqual(event[KEY]['w2'][1]['text'], changed)
        self.assertEqual([c['index'] for c in body(calls['local'])['cases']], [2, 1])
        self.assertEqual([c['index'] for c in body(calls['whole'])['answer']], [1, 2])

    def test_single_position_still_requires_native_admission(self):
        _, baseline, original = deliver(cfg=config(), second=False)
        self.assertEqual(list(original), ['write', 'complete'])
        self.assertEqual(baseline['status'], 'no_valid_input')
        state, event, calls = deliver(second=False, veto=[1])
        self.assertEqual(list(calls), ['write', 'complete', 'local'])
        self.assertEqual(event[KEY]['positions'][0]['outcome'], 'local_rejected')
        self.assertTrue(event['fallback'])
        self.assertEqual(state.answer, event['original'])
        state, event, calls = deliver(second=False)
        self.assertEqual(list(calls), ['write', 'complete', 'local', 'whole'])
        self.assertEqual(event['final_indices'], [1])
        self.assertEqual(state.answer, event['first_draft'])

    def test_vetoes_and_fallback(self):
        for options, outcome in [
                (dict(veto=[1]), 'local_rejected'), (dict(reject=[1]), 'whole_rejected'),
                (dict(veto=[1, 2]), 'local_rejected'), (dict(reject=[1, 2]), 'whole_rejected'),
                (dict(safe=False), 'residual_unresolved'), (dict(reject=[77]), 'bad_indices'),
                (dict(override={'local': dict(sentences=[])}), 'local_unresolved'),
                (dict(fail='local'), 'local_failure'), (dict(fail='whole'), 'whole_failure')]:
            with self.subTest(options=options):
                state, event, calls = deliver(**options)
                self.assertEqual(event[KEY]['positions'][0]['outcome'], outcome)
                self.assertEqual(event[KEY]['rolled_back'], [1])
                self.assertEqual(event['attempts'], len(calls))
                if options in (dict(veto=[1]), dict(reject=[1])):
                    self.assertEqual(event['final_indices'], [2])
                    self.assertEqual(state.answer, [dict(text=SECOND, spans=['loom#2'])])
                else:
                    self.assertTrue(event['fallback'])
                    self.assertEqual(state.answer, event['original'])
                    self.assertEqual(state.evidence, event['prior_evidence'])
                if 'veto' in options:
                    self.assertEqual('whole' in calls, len(options['veto']) == 1)
                    if 'whole' in calls:
                        self.assertEqual([x['index'] for x in body(calls['whole'])['answer']], [2])

    def test_failed_completion_never_uses_draft(self):
        for options in (dict(fail='complete'), dict(override={'complete': {}})):
            state, event, calls = deliver(**options)
            self.assertEqual(event['reason'], 'complete_failure')
            self.assertNotIn(KEY, event)
            self.assertEqual(state.answer, event['original'])
            self.assertEqual(digests(calls), PREFIX)

    def test_other_paths_unchanged(self):
        for relation, conditioned in ((False, True), (True, False), (True, 1), (True, None)):
            cfg = config(relation_completion=relation)
            cfg['study_binding']['question_conditioned'] = conditioned
            before = deliver(cfg=cfg)[2]
            cfg['full_writer'][KEY] = True
            _, event, after = deliver(cfg=cfg)
            self.assertNotIn(KEY, event)
            self.assertEqual(before, after)
        with patch.dict(sys.modules, dict(tantivy=ModuleType('tantivy'))):
            from medharness import relation_completion
            plan = dict(position=1, sides=[dict(position=2, result='S1')])
            with patch.object(relation_completion, 'offer', return_value=plan):
                keep = dict(complete=dict(decision='keep', witnesses=[]))
                _, event, calls = deliver(override=keep)
                self.assertEqual(event['relation_completion']['status'], 'keep')
                self.assertNotIn(KEY, event)
                self.assertEqual(calls, deliver(cfg=config(), override=keep)[2])

    def test_carry_keeps_its_own_path(self):
        def carry(state, payload, aliases, uses, rows):
            return [dict(rows[0], source_ids=['S3', 'S2', 'S1']), rows[1]], [dict(position=1)]

        with patch.dict(sys.modules, dict(tantivy=ModuleType('tantivy'))):
            from medharness import registration_carry
            with patch.object(registration_carry, 'apply', side_effect=carry):
                _, event, calls = deliver(cfg=config(carry_registration=True, reversible_completion=True))
                self.assertEqual(event['carry_registration'], [dict(position=1)])
                self.assertEqual(event[KEY]['rolled_back'], [])
                self.assertEqual(event['candidate'][0]['text'], BAD)
                self.assertEqual(calls, deliver(cfg=config(carry_registration=True))[2])


class Offline(unittest.TestCase):
    def setUp(self):
        from medharness.reversible_completion import propose
        self.propose = propose
        self.payload, self.aliases, _ = full_writer.project(fixture())
        self.event = deliver(cfg=config())[1]

    def review(self, snapshot, **options):
        return self.propose(config(**options), self.payload, self.aliases, snapshot)

    def test_prior_snapshot_is_pure_and_recomputes_flags(self):
        before = copy.deepcopy((self.payload, self.aliases, self.event))
        result = self.review(self.event)
        self.assertEqual(result['proposed'], [1])
        self.assertEqual(result['positions'][0]['w2_flags'], ['unlocated_number'])
        self.assertEqual(result['positions'][0]['w1_flags'], [])
        self.assertNotIn('outcome', result['positions'][0])
        self.assertEqual(before, (self.payload, self.aliases, self.event))
        self.event['flags'] = [[], []]
        self.assertEqual(self.review(self.event), result)
        self.assertIsNone(self.review(deliver()[1]))

    def test_snapshot_gates(self):
        for options in (dict(enabled=False), dict(order='text_first'), dict(revision='original'),
                        dict(relation_completion=1), dict(relation_witnesses=True),
                        dict(evidence_menu=True), dict(outcome_map='map'), dict(reminder=True)):
            self.assertIsNone(self.review(self.event, **options))
        for change in (dict(aliases={}), dict(first_draft=[]), dict(order='text_first'),
                       dict(relation_completion=dict(status='offered')), dict(uses=[])):
            self.assertIsNone(self.review(dict(self.event, **change)))

    def test_citations_and_card_expansion(self):
        for fields in (['candidate'], ['first_draft'], ['candidate', 'first_draft']):
            for path in (['loom#1', 'loom#0'], ['loom#2'], ['loom#0'], ['loom#0', 'loom#1', 'loom#2']):
                snapshot = copy.deepcopy(self.event)
                for field in fields:
                    snapshot[field][0]['spans'] = path
                self.assertEqual(self.review(snapshot)['proposed'], [])
        for uses in ([], 'U1', ['U1'], ['U1', 'U1'], ['U2', 'U1'], ['U7'], ['U1', 'U2', 'U3']):
            self.assertEqual(self.review(dict(self.event, uses=[uses, ['U3']]))['proposed'], [])
        _, event, _ = deliver(uses=['U1', 'U1'])
        self.assertEqual(event['collapsed_uses_positions'], [1])
        self.assertEqual(event[KEY]['rolled_back'], [])

    def test_allowed_statistics(self):
        for text in (BAD, W1.replace('20%', '20% (90% confidence interval: 11%–28%)'),
                     W1.replace('20%', '20% ± 5%'), W1[:-1] + ', p < 0.03.',
                     W1[:-1] + ' (SE = 1.5%).', W1[:-1] + ' (n=32).'):
            with self.subTest(text=text):
                self.event['candidate'][0]['text'] = text
                self.assertEqual(self.review(self.event)['proposed'], [1])

    def test_rewrites_and_ambiguous_additions(self):
        for text in (BAD.replace('more', 'fewer'), BAD.replace('hour 3', 'hour 8'),
                     BAD.replace('amber', 'blue').replace('than blue', 'than amber'),
                     BAD.replace('sorted', 'did not sort'), BAD.replace('20%', '22%'),
                     BAD.replace('tiles', 'square tiles'), BAD.replace('tiles', 'tiles per minute'),
                     BAD.replace('blue', 'blue only'), BAD.replace('tiles', 'tiles in the small batch'),
                     BAD.replace('hour 3', 'hour 3 ± 2'), BAD.replace('20%', '20'),
                     W1.replace('3', '3 ± 5'), W1.replace('tiles', 'tiles from bin 73'),
                     W1[:-1] + ' (batch-27).', W1[:-1] + ' (14).', W1[:-1] + ' (n=32, blue only).',
                     W1[:-1] + ' [14].', W1 + ' Extra 72.', W1[:-1] + ' (n=32) (p=0.02).'):
            with self.subTest(text=text):
                self.event['candidate'][0]['text'] = text
                self.assertEqual(self.review(self.event)['proposed'], [])

    def test_corrected_reversal_and_dirty_draft(self):
        for first in (W1.replace('more', 'fewer'), W1.replace('20%', '24%'),
                      W1.replace('20%', '73%'), W1.replace('tiles', 'tiles in all bins'),
                      W1.replace('hour 3', 'hour 3 [2]')):
            with self.subTest(first=first):
                _, event, calls = deliver(first=first)
                self.assertEqual(event[KEY]['rolled_back'], [])
                self.assertEqual(event['final_indices'], [2])
                self.assertEqual(calls, deliver(cfg=config(), first=first)[2])
        self.event['first_draft'][0]['text'] = W1.replace('20%', '73%')
        self.event['candidate'][0]['text'] = BAD.replace('20%', '73%')
        self.assertEqual(self.review(self.event)['positions'][0]['reason'], 'dirty_first_draft')

    def test_no_numeric_token_splitting_or_metadata_false_trigger(self):
        src = self.payload['sources']['S3']
        src['text'] += ' Counts were 3.5 and 1,000 with digits 1 and 000.'
        for value, split in (('3.5', '3 (n=32).5'), ('1,000', '1 (n=32),000')):
            self.event['first_draft'][0]['text'] = f'The count was {value}.'
            self.event['candidate'][0]['text'] = f'The count was {split}.'
            check = self.review(self.event)['positions'][0]
            self.assertEqual(check['w1_flags'], [])
            self.assertEqual(check['w2_flags'], ['unlocated_number'])
            self.assertEqual(check['reason'], 'unsafe_change')
        src['year'] = 2031
        self.event['candidate'][0]['text'] = 'The count was 1,000 (n=2031).'
        self.assertEqual(self.review(self.event)['positions'][0]['reason'], 'clean_completion')


if __name__ == '__main__':
    unittest.main()
