import json
import tempfile
from pathlib import Path
from copy import deepcopy
import unittest
from scripts import q1_readers as q


def row(n=1):
    question='What did J submit?';sid=str(n)
    a=dict(metadata=dict(info_need_id=sid,info_need=question),sentences=[dict(sentence1=dict(text='J submitted 8 cards in the 2082 report.',supported_citations=['7']))],references=[dict(reference_id='7',record_id='R',ref_excerpt='J submitted 8 cards.')])
    return dict(qid=sid,family='j',answer=a,question=question,bibliography={'7':dict(title='J report',year=2082)},nuggets=[dict(id='a',text='J submitted eight cards according to the 2082 report.')],conflicts=[])


def simulated(job):
    v=q.ballot.form(job['request_id'],job)
    if job['task']!='match':
        v.update(claims=[[1,'1:*','J submitted 8 cards in the 2082 report.',0,'Y',['1:*'],'Report label from linked metadata.']],metadata=[[1,1,'year',2082]],events=[],nonclaims=[])
    if job['task']!='inventory': v.update(facts=[[1,[['SQM',[1]]],'All present.']],conflicts=[])
    return v


class TestReader(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup);self.root=Path(temp.name);self.rows=[row(),row(2)]

    def run_phase(self,method,prior=None):
        r=q.stage(self.root/'home',method,self.rows,size=2,rooms=self.root,prevpin=prior)
        self.assertEqual(len(r['rooms']),1)
        room=Path(r['rooms'][0]['path']);job,=q.unpack((room/'requests.jsonl').read_bytes()); data=job['data']
        if method=='inventory':self.assertEqual(set(data),{'sentences','bibliography','excerpts'})
        if method=='match':
            self.assertEqual(set(data),{'sentences','claims','events','facts','conflicts'})
            self.assertEqual(set(data['claims'][0]),{'id','sentence','quote','duplicate_of'})
            self.assertEqual(set(data['sentences'][0]),{'sentence','text'})
        v=simulated(job);(room/'my.jsonl').write_bytes(q.encode([v]));(room/'judgments.jsonl').write_bytes(q.encode([q.ballot.convert(job,v)]));dig=q.file_hash(room/'judgments.jsonl')
        with self.assertRaises(ValueError):q.collect(self.root/'home',method,self.rows,r['sha256'],['bad'])
        return q.collect(self.root/'home',method,self.rows,r['sha256'],[dig])['sha256']

    def check_score(self,task,lock):
        scores=q.score(self.root/'home',self.rows,task,lock)
        self.assertEqual(len(scores),2)
        for output in scores.values():
            self.assertEqual(output['covered'],['a']);self.assertEqual(output['strict_excerpt'],{'covered':[],'matched':0,'unsupported':1})
        with self.assertRaises(ValueError):q.score(self.root/'home',self.rows,task,'bad')

    def test_direct(self): self.check_score('direct',self.run_phase('direct'))
    def test_two_views(self): self.check_score('match',self.run_phase('match',self.run_phase('inventory')))
    def test_no_early_match(self):
        with self.assertRaises(FileNotFoundError): self.run_phase('match')
    def test_no_metadata_borrow(self):
        k,data=q.views(row());job=q.make('inventory',k,data); v=simulated(job)
        for field in [[1,2,'year',2082],[1,1,'year',2081],[1,1,'title','X']]:
            v['metadata']=[field]
            with self.assertRaises(ValueError):q.ballot.convert(job,v)
    def test_block_content_change(self):
        h=self.run_phase('inventory');self.rows[1]['answer']['references'][0]['ref_excerpt']='Different.'
        with self.assertRaises(ValueError):self.run_phase('match',h)
    def test_omit_unlinked_excerpts_and_text(self):
        item=row();item['answer']['references'].append(dict(reference_id='8',record_id='X',ref_excerpt='Out of context.'))
        k,x=q.views(item);job=q.make('inventory',k,x)
        self.assertNotIn('Out of context',str(job));self.assertNotIn(item['question'],str(job));self.assertNotIn('eight',str(job))
