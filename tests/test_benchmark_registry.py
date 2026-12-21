import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.benchmark_draw import draw, encode, sha, CLOSED
from scripts.benchmark_registry import (
    norm, project_label, publish, index, unpack, verify_disjoint, ROOT,
)


class TestRegistry(unittest.TestCase):
    def test_precommitted_shards(self):
        groups = draw()
        all_rows = sum(groups.values(), [])
        keys = {r['info_need_id'] for r in all_rows}
        self.assertEqual(len(keys), 12)
        self.assertFalse(keys & CLOSED)
        self.assertEqual(len({norm(r['info_need']) for r in all_rows}), 12)
        self.assertTrue(all(set(row) == {'info_need_id', 'info_need'} for row in all_rows))
        self.assertEqual([sha(encode(groups[k])) for k in ['devA', 'devB']], [
            'bb9c1a88473a29b1b9670a3489befcf8dd5331b160ef69c8fa7931416de5801b',
            '0cd16c814067dec974a08bf0dbc9a31f7e225d4c3987351a52196c512974278c',
        ])

    def test_manifest(self):
        manifest = (ROOT/'docs/benchmark/B1-manifest.json').read_bytes()
        self.assertEqual(sha(manifest), '8bb3ca84a0a26c2f42da311755a4a78ef589de6a577fb90a24d9d683eb79bac8')
        data = json.loads(manifest)
        self.assertFalse(any('w13' in a.lower() for a in data['inputs']))
        self.assertEqual(sum(s['targets'] for s in data['batches'].values()), 526)
        self.assertEqual(sum(s['questions'] for s in data['batches'].values()), 128)
        self.assertEqual(data['batches']['sample']['excluded'], 13)
        self.assertEqual(data['batches']['confirm']['cca'], {'negative':17,'positive':19,'unannotated':74})
        self.assertEqual(data['counts']['diagnostic'], 18)

    def test_duplicate_and_unsafe_identifiers(self):
        with self.assertRaises(ValueError):
            unpack(b'{"id":"a","id":"b"}')
        for ids in [['a','a'], ['../a'], [''], ['a/b']]:
            with self.assertRaises(ValueError):
                index([dict(id=i) for i in ids], 'id')
        self.assertEqual(norm(' Ｒesult  A\n'), norm('result a'))

    def test_collisions(self):
        a = {'qid':'x','topic_family':'topic','pmids':['5']}
        for b in [dict(a,qid='y',topic_family='other'),dict(a,qid='z',pmids=['6'],topic_family='TOPIC  ')]:
            with self.assertRaises(ValueError):
                verify_disjoint([a,b])

    def test_scoring_boundary(self):
        q = dict(qid='x',question='?',conflicts=[],nuggets=[dict(id='a',text='A'),dict(id='b',text='B')])
        one = dict(qid='x',kind='trace',target='a',status='verified',basis='full',errors=[],groups=[dict(complete=True,parts=['x'])])
        two = dict(qid='x',kind='trace',target='b',status='unscored',basis='partial',errors=[])
        label, bad, event = project_label(q,[one,two],True)
        self.assertEqual(label['nuggets'],[q['nuggets'][0]])
        self.assertEqual(label['excluded_nuggets'],[q['nuggets'][1]])
        self.assertEqual((bad,event),({'b':'partial'},'diagnostic'))
        for invalid in [[one],[one,one,two],[dict(one,groups=[]),two],[one,dict(two,status='verified')]]:
            with self.assertRaises(ValueError):
                project_label(q,invalid,True)

    def test_no_false_cca_negative(self):
        q = dict(qid='x',question='?',pmids=['1'],conflicts=[],
                 nuggets=[dict(id='a',text='A',source_span='abc',source_pmid='1')])
        one = dict(qid='x',kind='nugget',target='a',status='verified',errors=[],pmid='1',reconstructed='abc')
        self.assertEqual(project_label(q,[one],False)[2], 'unannotated')
        self.assertEqual(project_label(dict(q,contrast_reason='Both agree.'),[one],False)[2], 'negative')
        with self.assertRaises(ValueError):
            project_label(q,[dict(one,reconstructed='def')],False)

    def test_offline_snapshot_write_once(self):
        with TemporaryDirectory() as td:
            files, out = {'batch/input':b'content'}, Path(td)/'new'
            publish(files,out,verify=False)
            publish(files,out,verify=True)
            with self.assertRaises(ValueError):
                publish(files,out,verify=False)
            (out/'batch/input').write_bytes(b'changed')
            with self.assertRaises(ValueError):
                publish(files,out,verify=True)
