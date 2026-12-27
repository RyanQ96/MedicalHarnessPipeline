"""Fictional measurement controls for the S54 identifier scan only."""
import unittest
from . import completion_patch as cp
from .test_completion_patch import inputs, edit, pin


class Units(unittest.TestCase):
    def test_preserved(self):
        for spec in ('8 W/m2', '8 W/m²', '5 mmol/m3', '5 mg/m2', '4.2 J/m³'):
            text = 'The output was ' + spec + ' on the rig.'
            body, uses, draft, _ = inputs((['U1'], text))
            body['sources'][draft[0]['source_ids'][0]]['text'] = text
            rows, log = cp.apply(body, uses, draft, pin(body, draft),
                                 {'sentence1': [edit('The output', 'The observed output')]})
            self.assertEqual(log['changed'], [1], spec)
            self.assertEqual(rows[0]['text'], text.replace('The output', 'The observed output'))
            self.assertEqual(rows[0]['source_ids'], draft[0]['source_ids'])

    def test_no_evidence(self):
        row = dict(text='The output was 8 W/m2.', source_ids=['S1'])
        for source in ('18 W/m2', '8 g/m2', '8 W/m3', '8 W/m', '8 W/m2xyz', '1.8 W/m2'):
            self.assertTrue(cp._has_id(row['text'], row, {'S1': {'text': source}}))
        self.assertTrue(cp._has_id(row['text'], row, {'S1': {'text': '8 W/m3'}, 'S2': {'text': row['text']}}))

    def test_new_id_or_change(self):
        row = dict(text='Observed 8 W/m2.', source_ids=['S1'])
        sources = {'S1': {'text': '8 W/m2 and 8 W/m3 and 9 W/m2.'}}
        for other in ('8 W/m2, 8 W/m2', '8 W/m3', '8 W/M2', '9 W/m2', 'm2', 'M2',
                      '8 W/m2; U1', '8 W/m2; M2', '8 W/m2; P1', '8 W/m2; W1',
                      '8 W/m2; S4', '8 W/m2 [1]', '8 W/m2; PMID', '8 W/m2; DOI'):
            self.assertTrue(cp._has_id(other, row, sources), other)

    def test_native_flags_still_apply(self):
        text = 'The output was 8 W/m2 on the rig.'
        body, uses, draft, _ = inputs((['U1'], text))
        body['sources'][draft[0]['source_ids'][0]]['text'] = text
        for replacement in ('The output at 973 hours', 'The M2 output', 'The output [23]'):
            rows, log = cp.apply(body, uses, draft, pin(body, draft),
                                 {'sentence1': [edit('The output', replacement)]})
            self.assertEqual(log['rejected'], [1])
            self.assertEqual(rows, draft)
