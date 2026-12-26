"""CPU fictional warehouse. Never import guard, assets, models, real question files or service code."""
import sys,os,json,contextlib,io,tempfile,unittest,threading,time,types
from pathlib import Path as P
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
os.umask(0o077);sys.path.insert(0,str(P(__file__).resolve().parent));import quality as q
q.sources();cli=q.science();template=q.config();cfg=q.expected(cli,template);git=cli.git_state()
assert git==dict(commit=q.HEAD,dirty=False)
import billing as b,run06
assert len(b.PRIOR)==3
from medharness import pipeline,full_writer as fw,scope_synthesis as scope
from medharness.llm import LLM
from scripts import full_writer_meter as meter
from types import SimpleNamespace as NS
fixture=types.ModuleType('depot');fixture.__file__=str(q.R/'fixture25.py')
exec(compile(q.read(P(fixture.__file__),'0ac2ec1bcff8859b392129b4fb9d5e96ddda385ef60f4e0c8ac7ceb7b1f2c14d'),fixture.__file__,'exec'),vars(fixture))

def deny(event,args):
    if event in ('socket.connect','socket.bind','socket.getaddrinfo','subprocess.Popen','os.system','os.fork') or (event=='import' and args[0].split('.')[0] in ('torch','a100_service_guard','transformers')):raise AssertionError(event)
    if event=='open' and isinstance(args[0],(str,bytes)):
        name=os.fsdecode(args[0]);blocked=('/cmp25-r2-00/','/scope-devA-1223/','/quality-00-1224/','/a100-models/','/dev/nvidia','/devA/assets.json','/night-devB-1223/','/a100_service_guard.py')
        if any(z in name for z in blocked):raise AssertionError('forbidden file')
sys.addaudithook(deny)

def sample(schema):
    if 'enum' in schema:return schema['enum'][0]
    k=schema.get('type');p=schema.get('properties',{})
    if k=='object':return {a:sample(p[a]) for a in schema.get('required',list(p))}
    if k=='array':return [sample(schema['items']) for _ in range(schema.get('minItems',0))]
    if k=='string':return 'scanner'
    if k in ('number','integer'):return schema.get('minimum',1)
    if k=='boolean':return False
    return None

class Inventory:
    def __init__(self,mode):self.mode=mode;self.n=0;self.sent=0;self.scans=[];self.calls=[];self.guard_calls=0
    def guard(self):self.guard_calls+=1
    def build(self,h,config):
        h.cfg=config;h.llm=LLM(**config['llm'])
        def search(name):
            def f(*a):
                self.scans.append(name)
                if self.mode=='empty':return []
                if name=='dense':return ['north']
                if name=='full':return [dict(pmid='north',pmcid='shelf',pid='shelf:1',text=fixture.NORTH)]
                return [dict(pmid=k,title=v['title'],abstract=v['abstract'],year=2026,pmcid='shelf') for k,v in fixture.inventory(False).docs.items()]
            return f
        h.pubmed=NS(search=search('abstract'),get=lambda *a:search('abstract')()[0]);h.pmc=NS(search=search('full'))
        h.encoder=NS(score=lambda query,texts:[1.]*len(texts));h.dense=NS(search=search('dense'))
    @contextlib.contextmanager
    def opening(self,req,timeout):
        self.n+=1;body=json.loads(req.data);s=body['response_format']['json_schema']['schema'];value=sample(s)
        if self.n==1 and self.mode=='unknown':raise TimeoutError()
        if self.n==1:value={'queries':['scanners'],'facets':['Output'],'min_year':None}
        msg=dict(role='assistant',content=json.dumps(value),reasoning_content='NOT_IN_ANY_FILE')
        if self.mode=='leak':msg['content']='{"text":"<think>no"}'
        record=dict(model=body['model'],choices=[dict(finish_reason='stop',message=msg)],usage=dict(prompt_tokens=19,completion_tokens=7))
        with io.BytesIO(q.wire(record)) as stream:stream.status=200;yield stream
    def terminal(self,config,role,raw,*,transport_meta):
        tag=b.STEPS[len(self.calls)];self.calls.append(tag);d=fixture.payload(raw);rel=self.mode=='relation'
        if tag=='complete' and self.mode=='unknown_w':raise ConnectionError()
        transport_meta['http_status']=200
        if self.mode=='native' and tag=='write':v=dict(sentences=[dict(uses=['U1'],text='Scanner output increased.')])
        elif self.mode=='native' and tag=='complete':v=dict(sentence1='Scanner output increased.')
        elif tag=='write':
            rows=[(['U1','U2'],fixture.WRONG),(['U3'],fixture.WEST)]
            if rel:rows=[([f'U{i}'],t) for i,t in enumerate([fixture.inventory(True).answer[0]['text'],fixture.NORTH,fixture.SOUTH,fixture.WEST],1)]
            v=dict(sentences=[dict(uses=k,text=t) for k,t in rows])
        elif tag=='complete' and rel:v=dict(decision='bind_higher',witnesses=[dict(result=x['result'],direction='higher') for x in d['comparisons']])
        elif tag=='complete':v=dict(sentence1=fixture.BOTH,sentence2=fixture.WEST)
        elif tag=='local':v=dict(sentences=[dict(index=x['index'],supported=self.mode!='veto',defect='') for x in d['cases']])
        else:v=dict(reject=[],residual_safe=True,defect='')
        return dict(prompt=200,completion=50,finish='length' if self.mode=='length' else 'stop',value=v)
    def pre_writer(self,h,s,acquired):
        # Extra native workers exercise original ContextVar propagation; no historical inputs.
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda i:LLM(**cfg['verifier']).chat([{'role':'user','content':'boxes'}],{'type':'object','properties':{}}),range(3)))
        s.log('retrieve',time.time(),tag='SEARCH_FOCUS',queries=['shelf'])
        chosen=fixture.inventory(self.mode=='relation');s.docs=chosen.docs;s.spans=chosen.spans
        s.events.extend(dict(e,seconds=0.0) for e in chosen.events[:-1]);s.log('scope_selection',time.time(),complementary={});s.log('scope_pool',time.time(),candidates={},eligible=[],facets=[])
        s.answer=[];scope.finish(h,s,({},{},[]),'G');s.answer=chosen.answer;s.evidence=chosen.evidence;return s

class Offline(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=q.R,prefix='sim-');self.addCleanup(tmp.cleanup);self.folder=P(tmp.name);old=P.cwd();os.chdir(self.folder);self.addCleanup(os.chdir,old)
    def run_one(self,mode='normal',tamper=None,folder=None):
        folder=folder or self.folder;case=self.case=Inventory(mode);bill=self.bill=b.Bill(folder,'stock',cfg,case.guard)
        text=fixture.inventory(False).question;question=folder/'question.jsonl';b.seal(question,dict(info_need_id='stock',info_need=text));conf=folder/'candidate.toml';b.put(conf,template)
        with contextlib.ExitStack() as st:
            for module,name,repl in [(cli,'git_state',lambda:git),(pipeline.Harness,'__init__',lambda h,cfg:case.build(h,cfg)),(meter,'_open',case.opening),(fw,'_local',case.terminal)]:st.enter_context(patch.object(module,name,repl))
            if mode not in ('empty','native'):st.enter_context(patch.object(pipeline.Harness,'finish_initial',lambda h,s,acquired:case.pre_writer(h,s,acquired)))
            if mode=='archive':st.enter_context(patch.object(meter,'_write',self.archive(meter._write)))
            if mode=='billfail':st.enter_context(patch.object(b,'seal',self.ledger(b.seal)))
            with contextlib.redirect_stdout(io.StringIO()),bill.install():
                cli.main(['run','--config',str(conf),'--questions',str(question),'--out',str(folder/'run')])
        if tamper:tamper(bill)
        digest,res=bill.publish(text,'fixture');pub=folder/'public';self.assertEqual(digest,q.sha((pub/'settled.lock').read_bytes()))
        for f,k in [('answers.jsonl','export'),('trace.json','trace'),('bill.json','bill')]:
            raw=(pub/f).read_bytes();self.assertEqual(q.sha(raw),res[k]);self.assertNotIn(b'NOT_IN_ANY_FILE',raw)
        self.assertEqual(res['usage']['attempts'],case.n+len(case.calls));self.assertEqual(res['usage']['prompt'],19*case.n+200*len(case.calls));self.assertEqual(res['usage']['completion'],7*case.n+50*len(case.calls));self.assertEqual(res['usage']['unknown'],0)
        self.assertTrue({'abstract','full','dense'}<=set(case.scans));return res
    @staticmethod
    def archive(orig):
        def write(p,r):
            if p.parent.name=='receipts':raise OSError('injected')
            return orig(p,r)
        return write
    @staticmethod
    def ledger(orig):
        def write(p,r):
            if p.name=='W2.json':raise OSError('injected')
            return orig(p,r)
        return write
    def test_cli_normal(self):
        result=self.run_one();self.assertFalse(result['comparison_fidelity']);self.assertFalse(result['writer_fallback']);self.assertEqual(tuple(self.case.calls),b.STEPS)
    def test_relation(self):
        result=self.run_one('relation');self.assertFalse(result['comparison_fidelity']);self.assertFalse(result['writer_fallback']);self.assertEqual(tuple(self.case.calls),b.STEPS)
    def test_veto_fallback(self):
        result=self.run_one('veto');self.assertTrue(result['writer_fallback']);self.assertEqual(len(self.case.calls),3)
    def test_empty_path(self):
        result=self.run_one('empty');self.assertEqual(result['reason'],'no_single_report');self.assertEqual(self.case.calls,[])
    def test_native(self):
        result=self.run_one('native');self.assertIn('scope_pool',result['stages']);self.assertIn('reconsider_action',result['stages'])
    def reject(self,mode,unknown=0,tamper=None):
        with self.assertRaises((OSError,RuntimeError,ValueError)):self.run_one(mode,tamper)
        self.assertFalse((self.folder/'public/settled.lock').exists());usage=self.bill.count()['usage'];self.assertEqual(usage['unknown'],unknown)
        self.assertEqual(usage['attempts'],self.case.n+len(self.case.calls));return usage
    def test_unresolved_upstream(self):self.assertEqual(self.reject('unknown',1)['known'],0)
    def test_unresolved_writer(self):self.reject('unknown_w',1);self.assertEqual(self.case.calls,['write','complete'])
    def test_bad_finish(self):self.reject('length');self.assertEqual(self.case.calls,['write'])
    def test_private(self):self.assertEqual(self.reject('leak')['completion'],7)
    def test_receipt_lost(self):self.assertEqual(self.reject('archive')['prompt'],19)
    def test_decoded_bill_lost(self):self.reject('billfail');self.assertEqual(self.case.calls,['write','complete'])
    def test_missing_start(self):self.reject('normal',tamper=lambda x:(x.up/'starts/00001.json').unlink())
    def test_renamed_wrong(self):self.reject('normal',tamper=lambda x:(x.up/'requests/00001.request').write_bytes(b'wrong'))
    def test_publish_fault(self):
        def collide(x):
            (x.root/'public').mkdir();(x.root/'public/answers.jsonl').write_bytes(b'old')
        self.reject('normal',tamper=collide);self.assertEqual((self.folder/'public/answers.jsonl').read_bytes(),b'old')
    def test_success_then_abort(self):
        one=self.folder/'one';one.mkdir();self.run_one(folder=one);p=one/'public/settled.lock';before=p.read_bytes();self.reject('unknown',1);self.assertEqual(before,p.read_bytes())
    def test_first_post_only(self):
        order=[]
        def idle(i):
            order.append(i)
            if not i:raise RuntimeError('first')
            return 'spare'
        self.assertEqual([x['ok'] for x in run06.post(NS(idle=idle),[NS(i=i,guard_lock=lambda:None,uid='spare') for i in range(2)])],[False,True]);self.assertEqual(order,[0,1])
    def test_final_audit(self):
        for state,expected in [('111 ZD',False),('222 S',False),('222 Z',True),('33 R',True),('',False)]:
            calls=[];guard=NS(cmd=lambda *a:state)
            servers=[NS(guard_lock=lambda:calls.append('lock')) for i in range(2)]
            with patch.object(run06,'verify_env',side_effect=lambda *a:calls.append('env')),patch.object(run06,'verify_assets',side_effect=lambda:calls.append('assets')),patch.object(run06,'read',return_value=b'{"services":[{"pid":111},{"pid":222}]}'):
                a=run06.final_audit(guard,servers,{},[],b'',{})
            self.assertEqual(a['ok'],expected);self.assertEqual(calls[:4],['lock','lock','env','assets'])
            if expected:self.assertEqual(calls[4:],['lock','lock'])
    def test_asset_failure_blocks_release(self):
        with patch.object(run06,'verify_env',return_value=None),patch.object(run06,'verify_assets',side_effect=ValueError):
            self.assertFalse(run06.final_audit(NS(),[],{},[],b'',{})['ok'])
    def test_single_observed_probe(self):
        calls=[]
        def cmd(*args):
            calls.append(args[2]);return '6, 0, 8.0, dummy' if args[2]=='0' else '6, 3, 8.0, dummy'
        def idle(i):
            obj=g.cmd('nvidia-smi','-i',str(i),'--query-gpu=memory.used,utilization.gpu,compute_cap,uuid','--format=csv,noheader,nounits')
            if int(obj.split(',')[1])>=2:raise RuntimeError('not idle')
            return 'dummy'
        g=NS(cmd=cmd,idle=idle);servers=[NS(i=i,uid='dummy',guard_lock=lambda:None)for i in (0,1)]
        rows=run06.measured_post(g,servers)
        self.assertEqual(calls,['0','1']);self.assertEqual([x['ok']for x in rows],[True,False]);self.assertIs(g.cmd,cmd)
        self.assertEqual(rows[1]['sample'],{'mib':6,'util_pct':3,'cc':'8.0'})
    def test_locked_control(self):
        self.assertTrue(q.HEAD=='5bbfd79ba1e84af8cb8817785c1648767dcd5258' and q.BASE=='105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d' and cfg['full_writer'].get('relation_completion')and cfg['study_binding']['question_conditioned'] is True)
        self.assertIs(cfg['full_writer']['carry_registration'],True)
        self.assertEqual(q.IDS,('W17_EXT_02',))
        self.assertNotIn('comparison_fidelity',cfg['full_writer'])
        self.assertNotIn('outcome_navigation',cfg['full_writer'])
        for k in ['llm','verifier']:
            self.assertEqual((cfg[k]['seed'],cfg[k]['timeout']),(25,900))
    def test_exclusion(self):
        with patch.object(b,'PRIOR',{q.sha(b'fictional')}):
            with self.assertRaisesRegex(RuntimeError,'prior unknown'):b.permit(b'fictional')
            b.permit(b'new')
    def test_blocked(self):
        self.assertNotIn('launch00',sys.argv)
        with self.assertRaises(RuntimeError):run06.no_remote('socket.connect',(None,('127.0.0.1',1)))
        self.assertFalse(any(m in sys.modules for m in ('a100_service_guard','torch','transformers')))

if __name__=='__main__':unittest.main(verbosity=2)
