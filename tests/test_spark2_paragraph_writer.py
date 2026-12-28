"""CPU-only T5.2 contracts using scripted network-delay reports."""
import json
import unittest
from copy import deepcopy

from spark2.pipeline import FailedSynthesis, Pipeline, to_submission
from test_spark2_result_focus import (
    A, B, C, FOCUS, LEFT, RIGHT, SYN, Script, endpoint, evidence, finding, fresh, line,
    packet, relation, replay,
)


PARAGRAPH = dict(FOCUS, paragraph_writer=True)


def sentence(text, *ids, group='E1', synthesis=False):
    return dict(cards=list(ids), endpoint=group, synthesis=synthesis, text=text)


class ParagraphScript(Script):
    async def chat(self, messages, **kw):
        if kw['tag'] == 'write' and 'sentences' in kw['schema']['properties']:
            self.calls.append(deepcopy((messages, kw)))
            return dict(sentences=deepcopy(self.rows))
        return await super().chat(messages, **kw)


def wire(calls):
    # Include schema property order, token budgets and other kwargs, not just prompts.
    return json.dumps(calls, ensure_ascii=False, separators=(',', ':')).encode()


class ParagraphWriter(unittest.IsolatedAsyncioTestCase):
    async def test_only_writer_changes_including_repair_recheck_and_both_rollbacks(self):
        with self.assertRaisesRegex(ValueError, 'requires result_focus'):
            Pipeline(None, None, None, dict(FOCUS, result_focus=False, paragraph_writer=True))
        client = ParagraphScript()
        bad = LEFT.replace('eligible stations', 'hill stations')
        client.write['E1']['findings'][0] = line(bad, A)
        client.rows = [sentence(SYN, A, B, synthesis=True), sentence(bad, A), sentence(RIGHT, B)]
        client.objection = bad
        client.edit = dict(old='hill stations', new='eligible stations')
        client.proposal = relation('misdirected', 1)
        client.scope = dict(action='narrow', index=2, alternative=0, old='stations',
                            new='coast stations', unit='1:S1')
        client.veto = dict(relation_whole='necessary_change', scope_whole='no_unique_loss')
        baseline, disabled, enabled = (deepcopy(client) for _ in range(3))
        old = await fresh(baseline)
        await fresh(disabled, dict(FOCUS, paragraph_writer=False))
        self.assertEqual(wire(baseline.calls), wire(disabled.calls))
        tr = await fresh(enabled, PARAGRAPH)
        self.assertEqual(len(enabled.requests('write')), 1)
        self.assertEqual(enabled.requests('write')[0][1], baseline.requests('write')[0][1])
        def other_calls(llm):
            return wire([(m, k) for m, k in llm.calls if k['tag'] != 'write'])
        self.assertEqual(other_calls(baseline), other_calls(enabled))
        self.assertEqual(len(enabled.requests('verify')), 4)
        self.assertEqual(len(enabled.requests('repair')), 1)
        self.assertEqual(tr['verify'][1]['recheck']['level_support'], 'no_level')
        for stage in ('scope', 'relation'):
            self.assertEqual(tr[stage + '_audit']['state'], 'reject_whole')
        self.assertEqual([s['text'] for s in tr['final']], [SYN, LEFT, RIGHT])
        self.assertEqual(to_submission(tr), to_submission(old))

    async def test_replay_crosses_three_groups_and_drafts_out_of_order(self):
        client = ParagraphScript()
        port = 'At port stations relay versus direct routing reduced delay by 2 ms.'
        client.packets.append(packet(3, 'Port', 'All ports were analyzed.', port))
        client.mapping = evidence(endpoint(finding(A, LEFT), name='mainland', compare=''),
                                  endpoint(finding(B, RIGHT), name='island', compare=''),
                                  endpoint(finding(C, port), name='port', compare=''))
        summary = 'All three networks favored relay for delay, but the island interval included no change.'
        client.rows = [sentence(summary, C, A, B, group='cross', synthesis=True),
                       sentence(port, C, group='E3'), sentence(LEFT, A), sentence(RIGHT, B, group='E2')]
        source = Script()
        source.packets = client.packets
        frozen = await fresh(source)
        before = deepcopy(frozen)
        tr = await replay(client, frozen, PARAGRAPH)
        self.assertEqual(frozen, before)
        self.assertEqual([k['tag'] for _, k in client.calls][:2], ['map', 'write'])
        schema = client.calls[1][1]['schema']
        self.assertEqual(schema['required'], ['sentences'])
        rows = schema['properties']['sentences']
        self.assertNotIn('maxItems', rows)
        item = rows['items']
        self.assertEqual(list(item['properties']), ['cards', 'endpoint', 'synthesis', 'text'])
        self.assertEqual(item['required'], list(item['properties']))
        self.assertEqual(item['properties']['cards']['items']['enum'], [A, B, C])
        self.assertEqual(item['properties']['cards']['minItems'], 1)
        joint, *details = tr['final']
        self.assertTrue(joint['synthesis'])
        self.assertNotIn(joint['endpoint'], ('port', 'island', 'mainland'))
        self.assertEqual([s['endpoint'] for s in details], ['port', 'mainland', 'island'])
        self.assertEqual(len(client.requests('verify')), 4)
        exported = to_submission(tr)
        self.assertEqual([r['record_id'] for r in exported['references']], ['PMID: 3', 'PMID: 1', 'PMID: 2'])
        self.assertEqual([s[f'sentence{i}']['supported_citations'] for i, s in enumerate(exported['sentences'], 1)],
                         [['1', '2', '3'], ['1'], ['2'], ['3']])
        self.assertNotIn('\n', exported['response_str'].split('\nReferences')[0])

    async def test_split_arms_remain_one_result_not_a_cross_report_summary(self):
        relay = 'After 6 weeks, delay with relay via cable was 8 ms.'
        direct = 'After 6 weeks, delay with direct routing was 12 ms.'
        combined = 'After 6 weeks, delay was 8 ms with relay via cable versus 12 ms with direct routing.'

        class Arms(ParagraphScript):
            async def chat(self, messages, **kw):
                out = await super().chat(messages, **kw)
                if kw['tag'] == 'read':
                    out['findings'].append(dict(out['findings'][0], claim=direct, evidence=['S4']))
                return out

        client = Arms()
        client.packets = [packet(1, 'Links', 'Delay was recorded on both routes.', relay)]
        client.packets[0]['units'].append(dict(id='S4', section='Results', text=direct))
        ref = 'P1.F2'
        client.mapping = evidence(endpoint(finding(ref, direct), name='direct', compare=''),
                                  endpoint(finding(A, relay), name='relay', compare=''))
        client.rows = [sentence(combined.replace(' versus', '\nversus'), A, ref, group='cross')]
        tr = await fresh(client, PARAGRAPH)
        self.assertEqual(len(tr['final']), 1)
        self.assertFalse(tr['final'][0]['synthesis'])
        self.assertEqual(tr['final'][0]['cards'], [A, ref])
        self.assertEqual(len(client.requests('verify')), 1)
        row = to_submission(tr)
        self.assertEqual(row['sentences'][0]['sentence1'], dict(text=combined, supported_citations=['1']))
        for text in (relay, direct):
            self.assertIn(text, row['references'][0]['ref_excerpt'])

    async def test_no_citation_salvage_or_cross_escape(self):
        client = ParagraphScript()
        client.packets.append(packet(3, 'Unmapped', 'Other routing.', 'The route was closed.'))
        client.mapping = evidence(endpoint(finding(A, LEFT)), endpoint(finding(B, RIGHT), name='island'))
        invalid = [sentence('Empty.'), dict(text='Absent.', endpoint='E1', synthesis=False),
                   sentence('Paper only.', 'P1'), sentence('Wrong endpoint.', B),
                   sentence('Unmapped.', A, C, group='cross'), sentence('Unknown.', A, 'P9.F2'),
                   sentence('False cross.', A, A, group='cross'), sentence('Wrong group.', A, group='E9'),
                   sentence('Missing side.', A, B), sentence('Invalid flag.', A, synthesis='false')]
        client.rows = invalid + [sentence(LEFT, A)]
        tr = await fresh(client, PARAGRAPH)
        self.assertEqual([s['text'] for s in tr['draft']], [LEFT])
        self.assertEqual(len(client.requests('verify')), 1)
        self.assertNotIn(C, client.requests('write')[0][1]['content'])
        client.rows = invalid
        client.calls.clear()
        with self.assertRaises(FailedSynthesis) as caught:
            await replay(client, tr, PARAGRAPH)
        self.assertEqual([k['tag'] for _, k in client.calls], ['map', 'write'])
        with self.assertRaises(ValueError):
            to_submission(caught.exception.trace)
