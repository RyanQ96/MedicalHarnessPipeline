"""Post-draft regression tests, with synthetic traces and in-process model replies only."""
import asyncio
import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from spark2 import compact, pipeline, run, throughput, witness

CFG = dict(bound_throughput=True, compact_verify=True)
STATEMENT = ('De Winter (2022) reported recovery among rural adults of 61% with novalorin '
             '150 mg once daily versus 43% with placebo.')
METHOD = 'In rural adults we compared a daily dose of 150 mg of novalorin with placebo.'
RESULT = 'Recovery was 61% on novalorin and 43% on placebo.'
NAME = 'LIGHT-3'


def trace(qid='example', t3=True, text=STATEMENT):
    packet = dict(key='a', pmid='123', pmcid=None, authors=['De Winter AB'], year=2022,
                  title='Rural care and recovery', journal='Mock', fulltext=False,
                  units=[dict(id='a8', text=METHOD, section='Methods'),
                         dict(id='a9', text=RESULT, section='Results'),
                         dict(id='a1', text='LIGHT-3 ClinicalTrials.gov trial registration.', section='Registration'),
                         dict(id='a2', text='LIGHT-4 studied othermedicine.', section='Background')])
    study = dict(label=NAME, design='randomized controlled trial',
                 intervention_or_exposure='novalorin', comparator='placebo', population='rural adults')
    if t3:
        study.update(role='primary', witness=['a8', 'a1'])
    card = dict(id='P17.F6', paper_key='a', title=packet['title'], study=study, evidence=['a9'],
                context=['a8', 'a1'] if t3 else ['a8'], num_flags=[])
    return dict(qid=qid, question='Which treatment?', cfg=dict(bound_throughput=True, study_witness=t3),
                plan=dict(entity_expansions=[dict(entity=n, named_study=True)
                                             for n in [NAME, 'LIGHT-4', 'De Winter']]),
                cards=[card], packets=[packet], draft=[dict(text=text, cards=['P17.F6'])],
                final=[dict(text='STALE')], verify=['STALE'], usage=dict(calls=1234))


def vote(recheck=False, **kw):
    return dict(dict.fromkeys((compact.RECHECK if recheck else compact.CHECK)['required'], 'pass'), **kw)


class Model:
    def __init__(self, *answers):
        self.answers, self.calls, self.ledger = list(answers), [], []

    async def chat(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        result = self.answers.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    async def close(self):
        pass


class CompactTests(unittest.TestCase):
    def replay(self, source, *answers):
        self.model = Model(*answers)
        pipe = pipeline.Pipeline(self.model, None, None, CFG)
        return asyncio.run(pipe.verify_frozen(source))

    def rejected(self, source, *answers):
        with self.assertRaises(pipeline.UnsupportedDraft) as ctx:
            self.replay(source, *answers)
        tr = ctx.exception.trace
        self.assertEqual(tr['final'], [])
        self.assertEqual(tr['draft'], source['draft'])
        self.assertEqual(tr['packets'], source['packets'])
        return tr['verify'][0]

    def test_separate_opt_in_and_bounded_verdict(self):
        with self.assertRaises(ValueError):
            pipeline.Pipeline(None, None, None, dict(compact_verify=True))
        for mode in [False, True]:
            pipe = pipeline.Pipeline(None, None, None, dict(bound_throughput=True, study_witness=mode))
            with self.assertRaises(ValueError):
                asyncio.run(pipe.verify_frozen(trace()))
        self.assertNotIn('names', throughput.CHECK['required'])
        self.assertIn('names', witness.CHECK['required'])
        for schema in (compact.CHECK, compact.RECHECK):
            self.assertFalse(schema['additionalProperties'])
            self.assertEqual(set(schema['properties']), set(schema['required']))
            self.assertLessEqual(len(schema['required']), 8)
            for field in schema['properties'].values():
                self.assertEqual(field['enum'], ['pass', 'fail', 'unclear'])

    def test_t1_and_t3_author_and_noncontiguous_dose(self):
        for t3 in (False, True):
            source = trace(t3=t3)
            before = deepcopy(source)
            tr = self.replay(source, vote())
            self.assertEqual(source, before)
            self.assertEqual(len(self.model.calls), 1)
            messages, kw = self.model.calls[0]
            self.assertEqual(kw['tag'], 'verify')
            self.assertEqual(kw['schema'], compact.CHECK)
            self.assertEqual(kw['retries'], 1)
            self.assertIn(STATEMENT, messages[1]['content'])
            self.assertIn('De Winter AB', messages[1]['content'])
            self.assertIn(METHOD, messages[1]['content'])
            self.assertNotIn('othermedicine', messages[1]['content'])
            self.assertNotIn('STALE', json.dumps(tr))
            self.assertEqual(tr['final'][0]['text'], STATEMENT)
            self.assertEqual(tr['cfg']['study_witness'], t3)
            self.assertNotIn('othermedicine', pipeline.to_submission(tr)['references'][0]['ref_excerpt'])

    def test_explicit_identity_checked_and_exported_on_both_inputs(self):
        for t3 in (False, True):
            named = STATEMENT.replace('De Winter', NAME)
            tr = self.replay(trace(t3=t3, text=named), vote())
            self.assertIn('LIGHT-3 ClinicalTrials.gov', pipeline.to_submission(tr)['references'][0]['ref_excerpt'])
            for wrong, issue in [(named.replace('LIGHT-3', 'LIGHT-4'), 'identity'),
                                 (named.replace('2022', '2019'), 'identity'),
                                 (named.replace('61%', '81%'), 'numbers'),
                                 (named.replace('novalorin', 'novalroin'), 'intervention')]:
                result = self.rejected(trace(t3=t3, text=wrong), vote(), dict(revised=''))
                self.assertIn(issue, result['problems'])

    def test_printed_author_is_not_an_intervention_or_trial_alias(self):
        source = trace(text=STATEMENT.replace('De Winter', 'NOVALERIN'))
        source['packets'][0]['authors'] = ['NOVALERIN AB']
        source['plan']['entity_expansions'].append(dict(entity='NOVALERIN', named_study=True))
        tr = self.replay(source, vote())
        self.assertIn('NOVALERIN AB', pipeline.to_submission(tr)['response_str'])
        source['packets'][0]['authors'] = ['NOVALERIN Investigators']
        self.assertIn('identity', self.rejected(source, vote(), dict(revised=''))['problems'])

    def test_fail_closed_on_missing_wrong_and_uncertain_verdicts(self):
        for axis in compact.CHECK['required']:
            result = self.rejected(trace(), vote(**{axis: 'unclear'}), dict(revised=''))
            self.assertEqual(result['problems'], axis)
        for answer in (None, {}, vote(names=[['Rural care']]), vote(arms='maybe'), RuntimeError('offline')):
            self.assertEqual(self.rejected(trace(), answer)['verdict'], 'error')
            self.assertEqual(len(self.model.calls), 1)
        source = trace()
        source['cards'][0]['context'].append('unknown')
        self.assertEqual(self.rejected(source)['verdict'], 'error')
        self.assertFalse(self.model.calls)

    def test_local_repair_and_independent_recheck(self):
        typo = STATEMENT.replace('novalorin', 'novalroin')
        source = trace(text=typo)
        tr = self.replay(source, vote(), dict(revised=STATEMENT), vote(True))
        self.assertEqual(tr['final'][0]['text'], STATEMENT)
        self.assertEqual(tr['final'][0]['revised_from'], typo)
        self.assertEqual([kw['tag'] for _, kw in self.model.calls], ['verify', 'repair', 'verify'])
        self.assertEqual(self.model.calls[-1][1]['schema'], compact.RECHECK)
        self.assertIn('Original: ' + typo, self.model.calls[-1][0][1]['content'])
        for answer in (vote(), vote(True, intervention='fail'), vote(True, preservation='unclear'),
                       vote(True, scope='fail'), RuntimeError('offline')):
            self.rejected(source, vote(), dict(revised=STATEMENT), answer)
        for wrong in [STATEMENT.replace('61%', '73%'), STATEMENT.replace('novalorin', 'othermedicine'),
                      STATEMENT.replace('61%', ''), typo]:
            self.rejected(source, vote(), dict(revised=wrong))
            self.assertEqual(len(self.model.calls), 2)

    def test_unsupported_label_can_be_replaced_only_with_supported_description(self):
        for source_mode in (False, True):
            source = trace(t3=source_mode, text=STATEMENT.replace('De Winter', 'LIGHT-4'))
            tr = self.replay(source, vote(identity='fail'), dict(revised=STATEMENT), vote(True))
            self.assertEqual(tr['final'][0]['text'], STATEMENT)
            result = self.rejected(source, vote(identity='fail'), dict(revised=STATEMENT.replace('rural ', '')))
            self.assertIn('repair_veto', result)
            self.assertEqual(len(self.model.calls), 2)

    def test_repair_cannot_swap_an_unsupported_drug_for_another(self):
        source = trace(text=STATEMENT.replace('novalorin', 'othermedicine'))
        record = self.rejected(source, vote(intervention='fail'), dict(revised=STATEMENT))
        self.assertIn('repair_veto', record)
        self.assertEqual(len(self.model.calls), 2)

    def test_cli_mixed_batch_retains_failed_draft_and_exits_nonzero(self):
        with tempfile.TemporaryDirectory(dir='.') as tmp:
            inputs = []
            for source in [trace('success', False), trace('rejected', True)]:
                path = Path(tmp, source['qid'] + '.json')
                path.write_text(json.dumps(source))
                inputs.append(str(path))
            out = Path(tmp, 'out')
            model = Model(vote(), vote(arms='fail'), dict(revised=''))
            argv = ['spark2.run', '--frozen-traces', *inputs, '--out', str(out),
                    '--cfg', json.dumps(CFG), '--concurrency', '1']
            with patch('spark2.llm.LLM', return_value=model), patch.object(sys, 'argv', argv), \
                    patch('traceback.print_exc'), patch('builtins.print'), self.assertRaises(SystemExit) as status:
                run.main()
            self.assertEqual(status.exception.code, 1)
            self.assertEqual([kw['tag'] for _, kw in model.calls], ['verify', 'verify', 'repair'])
            summary = json.loads((out / 'summary.json').read_text())
            self.assertEqual(summary['completed'], 1)
            self.assertEqual(list(summary['failures']), ['rejected'])
            self.assertEqual(len((out / 'answers.jsonl').read_text().splitlines()), 1)
            self.assertFalse((out / 'traces/rejected.json').exists())
            failed = json.loads((out / 'failures/rejected.json').read_text())
            self.assertEqual(failed['final'], [])
            self.assertEqual(failed['verify'][0]['problems'], 'arms')
            self.assertEqual(failed['packets'], trace()['packets'])
            self.assertEqual(failed['draft'], trace()['draft'])

    def test_cli_all_rejected_and_complete(self):
        for verdict, code in [(RuntimeError('offline'), 1), (vote(), 0)]:
            with tempfile.TemporaryDirectory(dir='.') as tmp:
                source = Path(tmp, 'source.json')
                source.write_text(json.dumps(trace()))
                out = Path(tmp, 'out')
                argv = ['spark2.run', '--frozen-traces', str(source), '--out', str(out), '--cfg', json.dumps(CFG)]
                with patch('spark2.llm.LLM', return_value=Model(verdict)), patch.object(sys, 'argv', argv), \
                        patch('traceback.print_exc'), patch('builtins.print'), self.assertRaises(SystemExit) as status:
                    run.main()
                self.assertEqual(status.exception.code, code)
                self.assertEqual((out / 'failures/example.json').exists(), bool(code))
                self.assertEqual(len((out / 'answers.jsonl').read_text().splitlines()), 1 - code)
                self.assertEqual(json.loads((out / 'summary.json').read_text())['completed'], 1 - code)
