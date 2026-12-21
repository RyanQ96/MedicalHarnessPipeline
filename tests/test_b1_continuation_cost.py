"""Offline arithmetic fixtures only; no file, endpoint, answer, label or grader dependencies."""
import unittest
from hashlib import sha256
from collections import Counter
from scripts import b1_continuation_cost as accounting
from scripts import b1_release as release


def fixture(extra=(1,)*8):
    ids=[f'unit-{i}' for i in range(1,37)]
    old=[];fresh=[];slots=[]
    def emit(dst,q,n,prompt,completion,start):
        result=[]
        for j in range(1,n+1):
            index=len(dst)+1
            v=dict(index=index,ordinal=j,qid=q,prompt=prompt,completion=completion,start=start,
                   request=sha256(f'{q}/{start}/{index}'.encode()).hexdigest(),error=None,
                   status=200,finish='length' if start==10 and index<=4 else 'stop')
            if start==10 and index==1:
                v['prompt']+=3070970-900*3354
                v['completion']+=546030-160*3354
            dst.append(v);result.append(v)
        return result
    def independent(rows):
        values=Counter()
        for v in rows:
            values.update(physical=1,prompt=v['prompt'],completion=v['completion'],length=int(v['finish']=='length'))
        return dict(values)
    history=[109]*27+[119,109,116,35,17,12,3,0,0]
    for slot,(q,n,m) in enumerate(zip(ids,history,[0]*28+list(extra),strict=True),1):
        rows=emit(old,q,n,900,160,10)+emit(fresh,q,m,3,2,30)
        slots.append(dict(slot=slot,source='reconstructed' if slot<=28 else 'continuation',
                          prior=n,new=m,paid=independent(rows)))
    barrier=dict(questions=8,prefix_questions=6,zero_prefix_questions=2,expected=292,routed=292,parsed=292,at=20)
    costs=dict(prior=independent(old),new=independent(fresh),prefix_already_paid=independent(old[-292:]),
               cumulative=independent(old+fresh))
    source=dict(plan='p',continuation_lock='r',prefix_receipt='g')
    provenance=dict(kind=accounting.KIND,rows=slots,costs=costs,source_hashes=source)
    complete=dict(archive=dict(kind=accounting.KIND,n=36,**{k:dict(v) for k,v in costs.items()}),
                  prior_seconds=2177.5,dispatch_seconds=90,elapsed=2267.5,plan='p',raw='r',gate='g',
                  usage=dict(prompt=len(fresh)*3,completion=len(fresh)*2,finish_stop=len(fresh)))
    return ids,old,fresh,barrier,provenance,complete


class Costs(unittest.TestCase):
    def test_frozen_cost_consumer_not_admission(self):
        result=accounting.reconcile(*fixture())
        self.assertIs(result['admissible'],False)
        self.assertEqual(result['already_counted_prefix']['physical'],292)
        physical=dict(attempts=0,dispatch_attempts=0,prompt=0,completion=0,errors=0,reserved=0,unknown_usage=0,context_skips=0)
        logical=dict(attempts=0,prompt_tokens=0,completion_tokens=0,missing_usage=0)
        observed=release._observed(result,physical,dict(logical={'P':logical},calls={}))
        self.assertEqual(observed['shared'],dict(attempts=3362,prompt_tokens=3070994,completion_tokens=546046))
        self.assertEqual(observed['finishes'],dict(finish_stop=3358,finish_length=4))

    def test_maximum_per_slot(self):
        result=accounting.reconcile(*fixture((91,84,165,183,188,197,200,200)))
        self.assertEqual(result['cost']['attempts'],3354+1308)
        with self.assertRaisesRegex(ValueError,'per-slot'):
            accounting.reconcile(*fixture((92,1,1,1,1,1,1,1)))

    def test_prefix_counted_twice(self):
        args=fixture()
        for obj in [args[-2]['costs'],args[-1]['archive']]:
            for key,value in obj['prefix_already_paid'].items():obj['cumulative'][key]+=value
        with self.assertRaisesRegex(ValueError,'cost disagreement'):accounting.reconcile(*args)

    def test_same_paid_request(self):
        args=fixture();args[2][0]['request']=args[1][-292]['request']
        with self.assertRaisesRegex(ValueError,'charged twice'):accounting.reconcile(*args)

    def test_lost_barrier_or_run_mix(self):
        for k,v in [('parsed',291),('routed',293),('at',31),('at',float('nan'))]:
            args=fixture();args[3][k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):accounting.reconcile(*args)
        for k,v in [('gate','other'),('raw','other'),('plan','other'),('elapsed',90)]:
            args=fixture();args[-1][k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):accounting.reconcile(*args)

    def test_preserve_old_truncations(self):
        args=fixture();args[1][0]['finish']='stop'
        with self.assertRaisesRegex(ValueError,'cost disagreement'):accounting.reconcile(*args)

    def test_missing_or_ambiguous_usage(self):
        for k,v in [('prompt',None),('completion',True),('error','timeout'),('status',500),('finish','unknown'),('index',2)]:
            args=fixture();args[2][0][k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):accounting.reconcile(*args)

    def test_slot_drift(self):
        args=fixture();args[-2]['rows'][28]['source']='reconstructed'
        with self.assertRaisesRegex(ValueError,'wrong source'):accounting.reconcile(*args)
        args=fixture();args[-2]['rows'][29]['paid']['completion']+=1
        with self.assertRaisesRegex(ValueError,'cost disagreement'):accounting.reconcile(*args)

    def test_well_formed_aggregate_but_wrong_fresh_cost(self):
        args=fixture();args[-1]['usage']['prompt']+=1
        with self.assertRaisesRegex(ValueError,'cost disagreement'):accounting.reconcile(*args)
