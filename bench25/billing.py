"""Narrow adapter around original meter and terminal transport. No live entry."""
import contextlib, json, os, threading, time
from collections import Counter
from dataclasses import fields
from unittest.mock import patch
from quality import check, sha, wire, read, HEAD, A

PRIOR = frozenset(json.loads(read(A/'unresolved.deny', 'a1ff4e016cc97c1d4c7c3c32a5fd74b79f0ffb80cfe805e0788bb3f2cb921f84')))
check(len(PRIOR)==2,'exclusion integrity')

def permit(raw):
    check(sha(raw) not in PRIOR, 'prior unknown')
from scripts import full_writer_meter as meter
from medharness import cli, export, full_writer as fw, scope_synthesis as scope
from medharness.pipeline import State, Harness

STEPS=('write','complete','local','whole')
KEYS=('model','request','status','prompt','completion','finish')

def sync(p):
    fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)

def put(p,b):
    tmp=p.with_name('.'+p.name+'.part')
    with tmp.open('xb') as f:f.write(b);f.flush();os.fsync(f.fileno())
    os.link(tmp,p);tmp.unlink();sync(p.parent);return sha(b)

def seal(p,v):return put(p,wire(v)+b'\n')
def obj(p):return json.loads(read(p))
def known(r):return all(type(r.get(k)) is int and r[k]>=0 for k in ('prompt','completion'))
def good(r):return known(r) and r['prompt']>0 and r['completion']>0 and r['status']==200 and r['finish']=='stop' and not r.get('error')

def totals(rows):
    rows=list(rows);b={}
    for model in sorted({r['model'] for r in rows}):
        subset=[r for r in rows if r['model']==model];ok=[r for r in subset if known(r)]
        b[model]=dict(attempts=len(subset),known=len(ok),unknown=len(subset)-len(ok),prompt=sum(r['prompt'] for r in ok),completion=sum(r['completion'] for r in ok))
    return dict(by_model=b,**{k:sum(a[k] for a in b.values()) for k in ('attempts','known','unknown','prompt','completion')})

class Bill:
    def __init__(self,folder,qid,cfg,guard):
        self.root=folder;self.qid=qid;self.cfg=cfg;self.guard=guard;self.up=folder/'upstream'
        self.started=time.monotonic();self.rows={};self.lock=threading.RLock();self.first=None;self.writer=[]
        self.capture=None;self.rounds=[];self.decodes=folder/'decoded';self.decodes.mkdir(mode=0o700)

    def stop(self,where,exc):
        with self.lock:
            if not self.first:self.first=dict(where=where,error=type(exc).__name__,at=time.time())

    def gate(self):
        check(not self.first and not (self.up/'fatal.json').exists(),'batch stopped');self.guard()

    def count(self):
        # Include every dangling start, never infer a zero or a completion from an attempted send.
        rows=dict(self.rows)
        for p in (self.up/'starts').glob('*.json'):
            if 'U'+p.stem in rows:continue
            r=obj(p);rows.setdefault('U'+p.stem,dict(model=r['model'],request=r['request'],status=None,prompt=None,completion=None,finish=None))
        return dict(qid=self.qid,first=self.first,usage=totals(rows.values()),calls=rows)

    @contextlib.contextmanager
    def install(self):
        original_open,usage,local,finish,retrieve=meter._open,meter._usage,fw._local,scope.finish,Harness.retrieve
        original_write=meter._write
        def watch(path,row):
            # A parse failure can occur after the HTTP context has closed. Do not let
            # a scientific caller which catches that exception start another request.
            if path.parent==self.up/'receipts' and (not good(row) or not isinstance(row.get('content'),str)):
                self.stop('incomplete_upstream',ValueError())
            if path==self.up/'fatal.json':self.stop('meter:'+row['reason'],meter.MeterError())
            try:
                original_write(path,row)
                if path.parent==self.up/'starts':
                    with self.lock:
                        key='U'+path.stem;check(key not in self.rows and row['qid']==self.qid,'upstream start')
                        self.rows[key]=dict(model=row['model'],request=row['request'],status=None,prompt=None,completion=None,finish=None)
            except BaseException as e:self.stop('meter_ledger',e);raise
        @contextlib.contextmanager
        def strict(req,timeout):
            try:
                check(not self.first,'stopped')
                permit(req.data)
                with original_open(req,timeout) as resp:
                    check(resp.status==200,'upstream status');yield resp
            except BaseException as e:self.stop('transport',e);raise
        def decode(record,result):
            try:
                usage(record,result);key='U%05d'%record['index'];row={k:record[k] for k in KEYS}
                with self.lock:
                    prior=self.rows[key];check(prior['status'] is None and prior['request']==row['request'] and prior['model']==row['model'] and record['qid']==self.qid,'upstream binding');self.rows[key]=row
                seal(self.decodes/(key+'.json'),row)
                check(good(row) and meter._public_content(record,result) is not None,'not completed public JSON')
            except BaseException as e:self.stop('decode',e);raise
        def terminal(cfg,role,raw,**kw):
            try:
                self.gate();n=len(self.writer);check(n<4 and not kw and cfg==self.cfg and role==('write','write','local','whole')[n],'writer order')
                permit(raw)
                body=json.loads(raw);cap=(2048,2048,3072,3072)[n];key='W%d'%(n+1)
                check(body['model']==cfg['llm' if n<2 else 'verifier']['model'] and body['max_tokens']==cap,'writer binding')
                start=dict(qid=self.qid,step=STEPS[n],model=body['model'],request=sha(raw),reserved=cap,at=time.time())
                seal(self.root/(key+'.start'),start);self.writer.append(start);meta={};clock=time.monotonic()
                row=self.rows[key]=dict(start,status=None,prompt=None,completion=None,finish=None)
                try:
                    a=local(cfg,role,raw,transport_meta=meta);row.update(status=meta.get('http_status'),prompt=a['prompt'],completion=a['completion'],finish=a['finish'] if a['finish'] in ('stop','length','content_filter','tool_calls') else 'other')
                    check(good(row) and row['completion']<=cap and row['prompt']+cap<=32768 and a['value'] is not None and not meter._PRIVATE.search(wire(a['value']).decode()),'writer response')
                    return a
                except BaseException as e:
                    self.stop('terminal',e);row['error']=type(e).__name__;raise
                finally:
                    row.update(status=meta.get('http_status'),seconds=round(time.monotonic()-clock,4));seal(self.decodes/(key+'.json'),row)
            except BaseException as e:self.stop('terminal_ledger_or_guard',e);raise
        def capture(h,s,shared,view):
            pool,nodes,facets=shared;e=s.events[-1]
            check(self.capture is None and s.qid==self.qid and e['stage']=='scope_pool' and view=='G' and list(pool)==e['eligible'] and facets==e['facets'],'scope binding')
            self.capture=sha(wire(dict(events=len(s.events),answer=s.answer,evidence=s.evidence,done=s.done,pool=list(pool),nodes=list(nodes),view=view)))
            return finish(h,s,shared,view)
        def dual(h,s,queries,tag,rrf_k=60):
            self.gate();check(s.qid==self.qid and h.cfg==self.cfg and h.pubmed is not None and h.pmc is not None and h.encoder is not None and h.dense is not None and (queries or tag=='SEARCH_EXPANDED'),'dual retrieval')
            result=retrieve(h,s,queries,tag,rrf_k=rrf_k)
            self.rounds.append(dict(tag=tag,queries=len(queries)));return result
        with meter.meter(self.up,[self.qid],self.gate),patch.object(meter,'_write',watch),patch.object(meter,'_open',strict),patch.object(meter,'_usage',decode),patch.object(fw,'_local',terminal),patch.object(scope,'finish',capture),patch.object(Harness,'retrieve',dual):
            yield
        self.gate()

    def verify(self,events):
        self.gate();up=self.up;starts=sorted(p.name for p in (up/'starts').iterdir());n=len(starts)
        check(1<=n<=200 and starts==[f'{i:05d}.json' for i in range(1,n+1)]==sorted(p.name for p in up.glob('*.json'))==sorted(p.name for p in (up/'receipts').iterdir()),'upstream incomplete')
        check(sorted(p.name for p in (up/'requests').iterdir())==[k.replace('.json','.request') for k in starts],'request inventory')
        for i,name in enumerate(starts,1):
            r=obj(up/name);start=obj(up/'starts'/name);receipt=obj(up/'receipts'/name);key='U%05d'%i
            check(r['index']==r['ordinal']==i and r['qid']==self.qid and good(r) and r['port']==meter._PORTS[r['model']] and all(r[k]==v for k,v in start.items()),'upstream receipt')
            check(all(r[k]==receipt[k] for k in (*KEYS,'error','index')) and isinstance(receipt['content'],str) and all(r[k]==self.rows[key][k] for k in KEYS),'upstream decode')
            check(sha(read(up/'requests'/(name[:-5]+'.request')))==r['request'],'request digest')
        check(len(self.rows)==n+len(self.writer) and sorted(p.name for p in self.decodes.iterdir())==sorted(k+'.json' for k in self.rows),'ledger coverage')
        for key,row in self.rows.items():check(good(row) and row==obj(self.decodes/(key+'.json')),'ledger drift')
        f=events[-1];items=[e for e in events if e['stage'].startswith('full_writer_')]
        check(f['stage']=='full_writer' and not f.get('error') and f['attempts']==len(self.writer)==len(items) and len(items) in (0,2,3,4),'terminal incomplete')
        check(f['reason'] in ('delivered','no_single_report','empty_after_admission') and f['fallback']==(f['reason']!='delivered'),'terminal fallback')
        check((not items)==(f['reason']=='no_single_report') and (len(items)==4 or f['fallback']),'skipped verification')
        for i,e in enumerate(items):
            key='W%d'%(i+1);r=self.rows[key];u=e['usage']
            check(self.writer[i]==obj(self.root/(key+'.start')) and e['stage']=='full_writer_'+STEPS[i] and e['valid'] and e['request_sha256']==r['request'] and all(u[k]==r[k] for k in ('model','prompt','completion')),'terminal receipt')
        return self.count()

    def publish(self,question,plan):
        out=self.root/'run';cfg=self.cfg;qid=self.qid;mf=obj(out/'manifest.json')
        check(mf['errors']==0 and mf['n']==1 and mf['plans_from'] is None and mf['config']==cfg and mf['git']==dict(commit=HEAD,dirty=False) and not read(out/'errors.jsonl'),'cli manifest')
        tb=read(out/'traces'/(qid+'.json'));t=json.loads(tb);ab=read(out/'answers.jsonl');row=json.loads(ab)
        check(len(ab.splitlines())==1 and not meter._PRIVATE.search(ab.decode()) and not meter._PRIVATE.search(tb.decode()),'public boundary')
        s=State(**{k.name:t[k.name] for k in fields(State)})
        check((s.qid,s.question)==(qid,question) and not export.verbatim_issues(s) and not t['verbatim_issues'] and row==export.render(s,cfg['team_id'],cfg['submission_id'],cfg['export']['citation_field']) and not export.audit([row])['warnings'],'export')
        events=s.events;by=lambda k:[e for e in events if e['stage']==k];counts=Counter(e['stage'] for e in events)
        check(len(by('plan'))==1 and not by('plan')[0].get('replay') and [r['tag'] for r in self.rounds]==['initial','SEARCH_EXPANDED'] and self.rounds==[dict(tag=e['tag'],queries=len(e['queries'])) for e in by('retrieve') if e['tag'] in ('initial','SEARCH_EXPANDED')] and by('compose') and by('expand') and self.capture and by('scope_selection') and 'complementary' in by('scope_selection')[0] and by('reconsider_action'),'stage path')
        merge,=by('scope_merge');f=events[-1];bill=self.verify(events);elapsed=round(time.monotonic()-self.started,3)
        check(not bill['usage']['unknown'] and not bill['first'],'unresolved')
        summary=dict(qid=qid,plan=plan,git=HEAD,question=sha(read(self.root/'question.jsonl')),export=sha(ab),trace=sha(tb),pre_merge=self.capture,elapsed=elapsed,rounds=self.rounds,stages=dict(counts),usage=bill['usage'],scope_fallback=merge['fallback'],withheld=merge.get('withheld_fills',[]),writer_fallback=f['fallback'],reason=f['reason'],comparison_fidelity=f.get('comparison_fidelity',False),relation_status=f.get('relation_completion',{}).get('status'),sentences=len(row['sentences']),refs=len(row['references']),errors=dict(Counter(e['stage'] for e in events if e.get('error'))))
        # Only the separately sealed, complete public set can be consumed. Original meter files stay private.
        pub=self.root/'public';pub.mkdir(mode=0o700);put(pub/'answers.jsonl',ab);put(pub/'trace.json',tb);summary['bill']=seal(pub/'bill.json',bill)
        sync(self.root);self.gate();digest=seal(pub/'settled.lock',summary)
        return digest,summary
