import json
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys
from scripts import q2_admin as a
from test_q1_readers import row


class BlindRepair(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.path=Path(tmp.name);self.home=self.path/'run';self.rows=[row(),row(2)]

    def outline(self,j):
        return dict(request_id=j['request_id'],claims=[[1,'1:2-4','J submitted 8 cards in the 2082 report.',0]],nonclaims=[],events=[],flags=[])

    def evaluate(self,j):
        return dict(request_id=j['request_id'],flags=[],support=[[1,'Y',['1:*'],'Eight cards and the printed date.']],metadata=[[1,1,'year',2082]],facts=[[1,[['SQM',[1]]],'Complete.']],conflicts=[])

    def run_reading(self,task,first=None):
        r=a.stage(self.home,task,self.rows,first,rooms=self.path);room,=r['rooms'];p=Path(room['path']);j,=a.unpack((p/'requests.jsonl').read_bytes());d=j['data']
        if task=='units':
            self.assertEqual(list(d),['sentences']);self.assertEqual(set(d['sentences'][0]),{'sentence','text'});v=self.outline(j)
        else:
            self.assertEqual(set(d),{'units','facts','conflicts','bibliography','sentences','excerpts'});self.assertEqual(set(d['units']),{'nonclaims','events','claims'});v=self.evaluate(j)
        (p/'my.jsonl').write_bytes(a.encode([v]));cmd=[sys.executable,'-B','ballot.py']
        for op in ('view','form'):self.assertTrue(subprocess.check_output(cmd+[op],cwd=p))
        (p/'judgments.jsonl').write_bytes(subprocess.check_output(cmd+['expand','my.jsonl'],cwd=p))
        dig=a.file_hash(p/'judgments.jsonl')
        with self.assertRaises(ValueError):a.collect(self.home,task,self.rows,r['sha256'],['bogus'])
        return a.collect(self.home,task,self.rows,r['sha256'],[dig])['sha256']

    def test_roundtrip(self):
        u=self.run_reading('units');h=self.run_reading('joint',u);v=a.verify(self.home,'joint',self.rows,h)
        self.assertEqual(len(v),2);self.assertEqual(v['1'],v['2']);self.assertEqual(v['1']['first']['claims'][0]['quote'],'submitted 8 cards')
        k,x=a.q.views(self.rows[0]);s=a.q.summary(k,v['1']['first'],v['1']['second'],v['1']['metadata']);self.assertEqual(s['covered'],['a']);self.assertEqual(s['strict_excerpt']['covered'],[])
        with self.assertRaises(ValueError):a.verify(self.home,'joint',self.rows,'bogus')

    def test_overlap(self):
        j=a.job('units',row());v=self.outline(j);v['claims'].append([2,'1:3-5','Another statement.',0])
        with self.assertRaisesRegex(ValueError,'overlapping'):a.b.convert(j,v)

    def test_no_verdict_or_hints(self):
        j=a.job('units',row());v=self.outline(j);v['support']=[]
        with self.assertRaises(ValueError):a.b.convert(j,v)
        v=self.outline(j);v['flags']=['Check the year'];y=a.b.convert(j,v)['judgment'];self.assertNotIn('Check the year',str(a.job('joint',row(),y)))

    def test_mismatch_abstention(self):
        j=a.job('units',row());first=a.b.convert(j,self.outline(j))['judgment'];job=a.job('joint',row(),first);v=self.evaluate(job);v.update(support=[[1,'X',[],'Wrong scope.']],metadata=[],flags=['mismatch'])
        with self.assertRaisesRegex(ValueError,'invalid ID'):a.b.convert(job,v)
        v['facts']=[[1,[],'No frozen unit']];self.assertEqual(a.b.convert(job,v)['judgment']['invalid'],[1])

    def test_no_new_or_missing_units(self):
        j=a.job('units',row());first=a.b.convert(j,self.outline(j))['judgment'];job=a.job('joint',row(),first);v=self.evaluate(job);v['support']=[]
        with self.assertRaises(ValueError):a.b.convert(job,v)
        v=self.evaluate(job);v['claims']=[[1,'1:*','new',0]]
        with self.assertRaises(ValueError):a.b.convert(job,v)

    def test_no_early_release(self):
        with self.assertRaises(FileNotFoundError):a.stage(self.home,'joint',self.rows,'unsigned',rooms=self.path)
