"""CPU only. Reuse the parent inventory harness and inject plain JSON responses."""
from itertools import permutations
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator as Validator

from medharness import fast_core as f
if __package__:
    from . import test_fast_r2_pair as toy
else:
    import test_fast_r2_pair as toy

BASE = '5915b6bced4cb09b2713f902a8b004d1dee8a356'
MODE = 'fast_pair_bind'


def compact(value):
    return json.dumps(value, separators=(',', ':'), ensure_ascii=False).encode()


def response_format(groups, bind=True):
    # Generate the actual Writer envelope for interleaved report memberships.
    cards, src, captured = {}, {}, []
    for i, report in enumerate(groups, 1):
        unit, sid = f'U{i}', f'S{i}'
        cards[unit] = dict(id=unit, facet='F1', result=[sid], context=[])
        src[sid] = dict(record_id=report, text='Stock declined.')

    def reply(tag, raw):
        captured.append(json.loads(raw)['response_format'])
        return dict(finish='stop', prompt=400, completion=20, value=dict(sentences=[
            dict(role='result', uses=['U1'], text='Stock declined.')]))

    state = f.State('warehouse', 'How did stock change?')
    h = SimpleNamespace(cfg=dict(fast=dict(admission='qwen', writer_pair=True, pair_bind=bind)))
    f._compose(state, f.Budget(h, state, reply), cards, src, facet_names={'F1':'stock'})
    return captured[0]


class BindTests(unittest.TestCase):
    def test_only_writer_contract_changes(self):
        for gap in (False, True):
            with patch.object(toy, 'BASE', BASE), toy.parent():
                _, _, old, original = toy.trial(gap=gap)
            self.assertEqual(toy.trial(gap=gap)[2:], (old, original))
            end, _, new, rendered = toy.trial(mode=MODE, gap=gap)
            self.assertEqual(end['reserved'], 3584 if gap else 2944)
            self.assertEqual(rendered, original)
            self.assertEqual(list(old), list(new))
            self.assertEqual([tag for tag in old if old[tag] != new[tag]], ['write'])
            wire = json.loads(old['write'])
            wire['response_format'] = json.loads(new['write'])['response_format']
            self.assertEqual(compact(wire), new['write'])
            self.assertEqual(len(new['write']) - len(old['write']), 440 if not gap else 523)
            self.assertEqual(wire['max_tokens'], 832)

    def test_all_ordered_paths_for_ten_interleaved_units(self):
        groups = 'ABCABBBAAA'
        schema = response_format(groups)['json_schema']['schema']
        Validator.check_schema(schema)
        item = schema['properties']['sentences']['items']
        valid = Validator(item).is_valid
        units = {f'U{i}':rid for i, rid in enumerate(groups, 1)}
        counts = [0, 0]
        for n in range(1, 5):
            for uses in permutations(units, n):
                row = dict(role='result', uses=list(uses), text='Stock declined.')
                single = len({units[u] for u in uses}) == 1
                self.assertEqual(valid(row), single, uses)
                counts[int(single)] += 1
                if not single:
                    self.assertTrue(valid(dict(row, role='relation')), uses)
        self.assertEqual(counts, [5590, 270])

    def test_form_size_and_single_report_identity(self):
        for groups, old, new in [('AABC',494,934), ('ABCDEFGHIJ',525,1542),
                                 ('AABBCCDDEE',525,1152), ('AAAABBBCCD',525,1074),
                                 ('AAAAABBBBB',525,918), ('ABBBBBBBBB',525,918)]:
            self.assertEqual(len(compact(response_format(groups, False))), old)
            self.assertEqual(len(compact(response_format(groups))), new)
        for groups in ['A', 'A'*10]:
            self.assertEqual(compact(response_format(groups, False)), compact(response_format(groups)))

    def test_mixed_result_stops_without_repair_even_if_decoder_disobeys(self):
        rows = [dict(toy.A, uses=['U1', 'U3']), toy.B]
        self.assertEqual(toy.trial(rows)[0]['status'], 'invalid_result_block')
        end, _, wires, answer = toy.trial(rows, mode=MODE)
        self.assertEqual((end['status'], end['incomplete']), ('invalid_write', ['write']))
        self.assertEqual(list(wires)[-1], 'write')
        self.assertFalse(answer['sentences'])
        # If schema enforcement is bypassed, Pair must independently reject it.
        with patch.object(f, '_bind_results', side_effect=lambda item, *_: item):
            self.assertEqual(toy.trial(rows, mode=MODE)[0]['status'], 'invalid_result_block')

    def test_ordered_sources_and_relation_hole(self):
        rows = [dict(toy.A, uses=['U2', 'U1']), toy.B, dict(toy.AB, uses=['U1', 'U2']),
                dict(toy.AB, uses=['U3', 'U2', 'U1'])]
        end, ev, wires, out = toy.trial(rows, mode=MODE)
        self.assertEqual(end['delivered'], ['D1', 'D2', 'D4'])
        self.assertEqual(ev['fast_static']['flags'], {'D3':['relation_needs_reports']})
        self.assertEqual(ev['fast_whole_check']['origin']['W3'], 'D4')
        links = toy.payload(wires['local'])['cases'][0]['links']
        self.assertEqual([l['unit'] for l in links], ['U3','U2','U1'])
        self.assertEqual(links[-1], dict(unit='U1', result=['S1'], context=['S3']))
        self.assertEqual(out['sentences'][2]['sentence3']['supported_citations'], ['2','1'])
        self.assertEqual(out['references'][0]['ref_excerpt'],
                         ' ... '.join(toy.REPORTS['harbor'][i] for i in (1,0,2)))

    def test_old_stops_and_budget(self):
        a, b, ab = toy.A, toy.B, toy.AB
        for rows, kw, reason in [
                ([a, b], dict(length='write'), 'invalid_write'),
                ([dict(a, uses=['U1', 'U1'])], {}, 'invalid_result_block'),
                ([dict(a, uses=['U0'])], {}, 'invalid_write'),
                ([dict(a, other=True)], {}, 'invalid_write'),
                ([b]*11, {}, 'invalid_write'),
                ([ab], {}, 'missing_result'),
                ([a,b,ab,a], {}, 'invalid_result_block'),
                ([a,b,ab], dict(local={'D1':'ok','D2':'ok'}), 'invalid_local'),
                ([a,b], dict(omit_whole=True), 'invalid_whole'),
                ([a,b], dict(residual='unsafe'), 'unsafe_residual')]:
            end, _, wires, out = toy.trial(rows, mode=MODE, **kw)
            self.assertEqual((end['status'], out['sentences']), (reason, []))
            self.assertEqual(end['attempts'], len(wires))
            self.assertFalse(end['atomic_fallback'])
        with self.assertRaisesRegex(ValueError, 'requires writer_pair'):
            toy.trial(mode=MODE, override=False)

    def test_valid_shape_cannot_prove_outcome_or_report(self):
        lines = ['Harbor had fewer pallets in stock.', 'Harbor had more returns.',
                 'The counts covered sealed stock.']
        with patch.dict(toy.REPORTS, harbor=lines):
            for uses, text in [(['U1','U2'], 'Harbor had fewer pallets and fewer returns.'),
                               (['U1'], 'Depot had fewer pallets.')]:
                rows = [dict(toy.A, uses=uses, text=text), toy.B]
                for options in [dict(local={'D1':'wrong', 'D2':'ok'}), dict(drop=['W1'])]:
                    end, _, wires, _ = toy.trial(rows, mode=MODE, **options)
                    self.assertEqual(end['delivered'], ['D2'])
                    self.assertIn('whole', wires)
                # Deliberate double false approval. Neither error is a schema violation.
                self.assertEqual(toy.trial(rows, mode=MODE)[0]['delivered'], ['D1', 'D2'])
