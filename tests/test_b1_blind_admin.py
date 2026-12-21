import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.b1_blind_admin import stage, receive, verify, bm, TAG
from scripts.benchmark_registry import encode, file_hash, unpack


class Admin(unittest.TestCase):
    def setUp(self):
        work=TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root=Path(work.name)
        self.home=self.root/'test'
        self.arms=['O','P']
        gold=self.root/'private'
        gold.write_bytes(encode([dict(qid='foo',question='Fictional question?',nuggets=[dict(id='one',text='Fictional result.')])]))
        text='Fictional result.'
        for arm in self.arms:
            path=self.root/f'input{arm}'
            path.write_bytes(encode([dict(metadata=dict(info_need_id='foo',team_id=arm),
                references=[dict(reference_id='r',ref_excerpt=text)],
                sentences=[dict(sentence1=dict(text=text,supported_citations=['r']))])]))
            bm.prepare(path,gold,self.home/arm,judge=TAG)

    def step(self,phase):
        x=stage(self.home,self.arms,phase,5,self.root)
        self.assertEqual(len(x['rooms']),1)
        room=Path(x['rooms'][0]['path'])
        r,=unpack((room/'requests.jsonl').read_bytes())
        msg=json.loads(r['messages'][1]['content'])
        self.assertFalse({'qid','arms','team_id','metadata'} & msg.keys())
        if phase==1:
            self.assertNotIn('facts',msg)
            obj=dict(claims=[dict(id=1,sentence=1,quote='Fictional result.',text='Fictional result.',
                     supported=True,duplicate_of=0,reason='same statement',evidence=[dict(ref=1,quote='Fictional result.')])],
                     nonclaims=[],events=[])
        else:
            self.assertNotIn('supported',msg['claims'][0])
            self.assertNotIn('excerpts',msg)
            obj=dict(facts=[dict(target=1,reason='exact',groups=[dict(claims=[1],same_study=True,
                          all_qualifiers=True,minimal=True)])],conflicts=[])
        v=room/'judgments.jsonl'
        v.write_bytes(encode([dict(request_id=r['request_id'],judgment=obj)]))
        return x['sha256'],v

    def test_deduplicate_and_score(self):
        for phase in (1,2):
            lock,v=self.step(phase)
            receive(self.home,phase,lock,[file_hash(v)])
        self.assertEqual(set(verify(self.home)),set(self.arms))
        self.assertEqual(bm.compare(self.home/'O',self.home/'P')['macro']['gnf1'],0)
        self.assertEqual(bm._verified(self.home/'P')[1]['macro']['gnf1'],1)

    def test_no_premature_release(self):
        lock,v=self.step(1)
        for pinned, hashes in [(lock,[]),('wrong',[file_hash(v)]),(lock,['wrong'])]:
            with self.assertRaises(ValueError):
                receive(self.home,1,pinned,hashes)
        for arm in self.arms:
            self.assertFalse((self.home/arm/'pass2.requests.jsonl').exists())

    def test_exact_cache_only(self):
        from scripts.b1_blind_admin import reuse_votes,request_pool
        for phase in (1,2):
            lock,v=self.step(phase)
            receive(self.home,phase,lock,[file_hash(v)])
        expected=verify(self.home)
        for phase in (1,2):
            pool=request_pool(self.home,self.arms,phase)[0]
            gold=bm._read_lock(self.home/'O/manifest.json')['gold_sha256']
            self.assertEqual(set(reuse_votes(self.home,phase,pool,gold,expected)),set(pool))
            self.assertEqual(reuse_votes(self.home,phase,{'unknown':{}},gold,expected),{})
            with self.assertRaises(ValueError):
                reuse_votes(self.home,phase,pool,'other',expected)
            with self.assertRaises(ValueError):
                reuse_votes(self.home,phase,{next(iter(pool)):{}},gold,expected)

    def test_changed_request(self):
        lock,v=self.step(1)
        (v.parent/'requests.jsonl').write_bytes(b'')
        with self.assertRaises(ValueError):
            receive(self.home,1,lock,[file_hash(v)])
