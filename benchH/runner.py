"""G paired intervention on the two confirmed clinical assignments. No discovery, retry, proxy, remote model, or cached response."""
import concurrent.futures as cf, contextlib,datetime as dt,hashlib,json,os,signal,socket,sys,threading,time,types,shutil
from pathlib import Path as P
Q=P(__file__).resolve().parent;H=lambda b:hashlib.sha256(b).hexdigest();D=Q.parent;O=Q/'assigned';now=time.monotonic_ns;V=P.home()/'MedicalHarness/.venv/bin/python';bench=D/'cmp25-r2/bench25';os.umask(0o077)
assert __debug__ and sys.flags.isolated and sys.dont_write_bytecode and P.cwd()==Q==P.home()/'MedHarnessCompute/cmp25-pair-structure-00' and P(sys.executable)==V
assert os.environ['AGENTCLOUD_SESSION_ID']=='97478af1-fe0a-4419-ba38-8c635991fbe8'and socket.gethostname()=='devvm24554.rva0.facebook.com'
assert os.environ['CUDA_VISIBLE_DEVICES']=='' and os.environ['GIT_OPTIONAL_LOCKS']=='0' and os.environ['TOKENIZERS_PARALLELISM']=='false' and all(os.environ[k]=='1'for k in ('HF_HUB_OFFLINE','HF_HUB_DISABLE_TELEMETRY','TRANSFORMERS_OFFLINE','GIT_NO_LAZY_FETCH'))
os.environ['PATH']='/usr/local/bin:/usr/bin:/bin';sys.pycache_prefix=str(Q/'no-bytecode');assert not os.path.lexists(sys.pycache_prefix)
INTAKE='d6c1d76d4a46319411658a2b37bd2202d22a3552d5e82a346fbf772ccc35d933';SOURCE='ee8b8141db0ca527134164f7609877433b6983632739bce05c3950f549079f79';GUARD='fb6ccdd6c9212aef788d529e60382e7a286366cb78c6fd150f4b24936bbf4493';METER='2b229fb9e6e8f95ee32397ab0cc86c3568597f7230cb27a7c514e1df5e77317b';OWNER='51e1125ee4ccf43e09476fbf063f5692d51824be8083e1da1454a4632db769b7'
assert H((Q/'intake.py').read_bytes())==INTAKE;sys.path.insert(0,str(Q));import intake as t
from intake import read,J
assert P(t.__file__)==Q/'intake.py';read(P(t.__file__),INTAKE);slots=t.slots+[('B4','W16_EXT_06','d013ddf205e321a54020c1cbcbac2841da6c1ed22eba3233c5850665fa091424')]
TARGET={'A4': ('7bbcebd8ffab1e4d1003427fa0adeaefa3732ea017531c42d3e0e69233d68365', ['U1', 'U3'], 2466), 'B1': ('8daf0bafe1aa9c81bfd576e0650844cb754306b06e86360d8dc11cc4029e9641', ['U2', 'U5'], 2982)}
ASSETS=[('qwen','a4aee8afcf2e0711942cf848899be66016f8d14a889ff9ede07bca099c28f715','5f9e4d4901a92b997e463c1f46055088b6cca5ca61a6522d1b9f64c4bb81cb42'),('gpt','f8d9255777615591a7cc1a7c932f5a69e181128902295e1b81221d20d983cac7','0614fe83cadab421296e664e1f48f4261fa8fef6e03e63bb75c20f38e37d07d3')]
DENY=frozenset(J(read(t.A/'unresolved.deny','a1ff4e016cc97c1d4c7c3c32a5fd74b79f0ffb80cfe805e0788bb3f2cb921f84')));assert len(DENY)==2
source=J(read(Q/'sources.lock',SOURCE));read(Q/'sources00.py',source['source_audit']);read(Q/'DESIGN.md',source['design']);read(Q/'offline.json','d0027a7bda0e1a5c7f105812ee18824f637cc4ae544f575f5a9ac68fdd5298e7');read(D/'cmp25-pair-G-00/assigned/release.json','f3462741c4458364888cfbae3b10d52d84e5ada0e2b4d972a1ae3755d2099896');read(D/'cmp25-pair-G-00/post-G.json','b5d2d335ce7c99f8e883bd451591fa33c77f64c3d8c03ea6a444b89483841082');assert list(source['arms'])==['A','B']
for k,v in source['arms'].items():
 base=t.A if k=='A' else t.B;assert v['pins']=={qid:pin for code,qid,pin in slots if code[0]==k};read(base/'post-r2-after-exit.json',v['post']);read(base/'run-r2/entry.json',v['entry']);end=J(read(base/'run-r2/settled.json',v['settlement']));assert not end['rc'];assert J(read(base/'r2-first/results.lock',end['files']['results.lock']))['pins']==v['pins']
 for name,pin in end['files'].items():read(base/'r2-first'/name,pin)
assert shutil.disk_usage(Q).free>100<<30

def load(f,h):
 m=types.ModuleType(f.stem);m.__file__=str(f);exec(compile(read(f,h),str(f),'exec'),vars(m));return m

def root():
 global p,fw,owner,guard
 t.roots();t.setup();p=t.paired;fw=t.api.fw
 read(bench/'scripts/__init__.py',H(b''));read(bench/'scripts/full_writer_meter.py',METER);sys.path.insert(0,str(bench));owner=load(D/'cmp25-r2b/bench25/owner25.py',OWNER);guard=load(D/'a100_service_guard.py',GUARD);assert P(guard.meter.__file__)==bench/'scripts/full_writer_meter.py'and p.MODELS==(t.api.p.QWEN,t.api.p.GPT)
 assert all(P(y.__file__).parent==t.R/'medharness'for x,y in sys.modules.items()if x.startswith('medharness.')and getattr(y,'__file__',None));assert t.api.validator.__module__=='jsonschema.validators'

def wire(x):return (json.dumps(x,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n').encode()
def sync(d):
 fd=os.open(d,os.O_DIRECTORY|os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def put(f,b):
 assert f.parent.resolve()==f.parent and not os.path.lexists(f)
 with f.open('xb') as out:out.write(b);out.flush();os.fsync(out.fileno())
 sync(f.parent);pin=H(b);read(f,pin);return pin
def seal(f,x):return put(f,wire(x))

def codecs():
 from tokenizers import Tokenizer
 from jinja2.sandbox import ImmutableSandboxedEnvironment as Env
 env=Env(trim_blocks=True,lstrip_blocks=True,extensions=['jinja2.ext.loopcontrols']);out=[]
 for tag,h,k in ASSETS:
  folder=D/'a100-models'/tag;tpl=env.from_string(read(folder/'chat_template.jinja',h).decode());enc=Tokenizer.from_str(read(folder/'tokenizer.json',k).decode());assert not enc.truncation and not enc.padding;out.append((tpl,enc))
 return out

def budget(cs,idx,raw):
 body=J(raw);which=int(idx>=2);tag=p.ROLES[idx];cap=p.CAPS[idx];assert H(raw) not in DENY and type(raw)==bytes and body['model']==p.MODELS[which]and body['max_tokens']==cap and body['temperature']==body['seed']==0
 assert set(body)=={'model','temperature','seed','max_tokens','messages','response_format','reasoning_effort'if which else 'chat_template_kwargs'}
 assert (body['reasoning_effort']=='low' if which else body['chat_template_kwargs']=={'enable_thinking':False});assert [m['role']for m in body['messages']]==['system','user'];assert all(set(m)=={'role','content'}and type(m['content'])==str and m['content']for m in body['messages']);t.api.validator.check_schema(body['response_format']['json_schema']['schema']);tpl,enc=cs[which];txt=tpl.render(messages=body['messages'],add_generation_prompt=True,enable_thinking=False,reasoning_effort='low',strftime_now=lambda fmt:dt.datetime.now().strftime(fmt));length=len(enc.encode(txt,add_special_tokens=False).ids);assert 0<length<=len(txt.encode()) and max(len(txt.encode()),length)+cap+1024<=32768
 return dict(step=p.STEPS[idx],role=tag,model=p.MODELS[which],request=H(raw),max_tokens=cap,estimated=length,bytes=len(raw),render_bytes=len(txt.encode()),reserve_pad=1024)

def item(slot,cs):
 key,qid,sha=slot;rel,s,cfg,row=t.inspect(*slot);assert p.digest(cfg)==t.CFG
 for i,k in enumerate(('llm','verifier')):assert (cfg[k]['base_url'],cfg[k]['timeout'],cfg[k]['model'])==(f'http://127.0.0.1:{32571+i}',900,p.MODELS[i])
 orig,changed,sch,targets=p._w1(t.api,p._state(t.api,s),cfg['full_writer'],'pair_structure');a,b=map(J,(orig,changed));pre=a['messages'][0].pop('content');post=b['messages'][0].pop('content');a_fmt=a.pop('response_format');b_fmt=b.pop('response_format');assert a==b and (key not in TARGET and post==pre and a_fmt==b_fmt or key in TARGET and post.startswith(pre.partition('\n\nReturn only a JSON object')[0])and list(b_fmt['json_schema']['schema']['properties'])==['relation','sentences'] and b_fmt['json_schema']['schema']==sch);left=budget(cs,0,orig);right=budget(cs,0,changed);folder=(t.A if key[0]=='A'else t.B)/'r2-first'/qid/'public';z=J(read(folder/'settled.lock',sha));bill=J(read(folder/'bill.json',z['bill']));assert left['estimated']==bill['calls']['W1']['prompt'] and t.api.validator is sys.modules['jsonschema'].Draft202012Validator
 if key in TARGET:assert 0<row['delta']<=3072 and (row['guided'],row['pair'],right['estimated'])==TARGET[key] and targets['pair']==row['pair']
 else:assert orig==changed and not row['pair'] and row['delta']==0
 row.update(w1=right,proposed_cfg=p.digest(p._candidate(cfg,'pair_structure')),qid=qid)
 return rel,s,cfg,row

def noop(rel,s,cfg,row):
 def forbidden(*a):raise AssertionError('transport prohibited')
 r=p.run(release=rel,trace=s,option=p.OPTIONS[0],science=t.pg,cfg=cfg,expected_w1_sha256=row['guided'],transport=forbidden);assert r.summary['noop']and not r.attempts and r.answer_bytes is None and r.trace is None;return r.summary

def plan():
 sys.addaudithook(t.offline);cs=codecs();rows=[]
 for slot in slots:
  rel,s,cfg,row=item(slot,cs);rows.append(row)
  if slot[0]not in TARGET:noop(rel,s,cfg,row)
  else:
   api=t.api;st=p._state(api,s);on=api.fw.project(st);control,changed,sch,targets=p._w1(api,st,cfg['full_writer'],'pair_structure');seen=[]
   class OfflineStop(BaseException):pass
   def no_post(k,raw):
    assert k=='write'and raw==changed;seen.append(H(raw));raise OfflineStop
   try:p.run(release=rel,trace=s,option=p.OPTIONS[0],science=t.pg,cfg=cfg,expected_w1_sha256=row['guided'],transport=no_post)
   except OfflineStop:pass
   else:raise AssertionError('missing changed request')
   assert seen==[row['guided']]
 return dict(created_for='CMP25-G2-prefix-only',runner=H(P(__file__).read_bytes()),source=SOURCE,intake=INTAKE,model_assets=ASSETS,guard=GUARD,meter=METER,science=t.CODE,option=p.OPTIONS[0],steps=p.STEPS,models=p.MODELS,caps=p.CAPS,deny=sorted(DENY),calls_max=8,completion_max=20480,rows=rows)

def limit_net(event,args):
 if event=='socket.connect':assert type(args[1])==tuple and args[1]in [('127.0.0.1',32571),('127.0.0.1',32572)]
 if event=='socket.getaddrinfo':assert args[0]=='127.0.0.1'and args[1] in (32571,32572)
 if event=='import':assert args[0].split('.')[0] not in ('torch','transformers','sglang')

def start_servers(pool,ss):
 jobs=[pool.submit(s.start) for s in ss];cf.wait(jobs);return [{k:x[k]for k in ('role','model','gpu','seconds')}for x in [j.result()for j in jobs]]

def close_servers(pool,ss):
 jobs=[pool.submit(s.close) for s in ss];cf.wait(jobs);rows=[]
 for j,s in zip(jobs,ss):
  try:z=j.result();assert s.p is None or s.p.poll() is not None;rows.append(dict(role=s.tag,closed=True,detail=z))
  except BaseException as e:rows.append(dict(role=s.tag,closed=False,error=type(e).__name__))
 pin=seal(O/'closed.json',rows);assert all(r['closed']for r in rows);return pin

def run_child(pid,ss,lock,epoch):
 failed=threading.Event();seen=set();done={};ledger=[];active=None
 def stop(sig,frame):failed.set()
 for sig in (signal.SIGTERM,signal.SIGHUP,signal.SIGINT):signal.signal(sig,stop)
 def gate():
  assert os.getppid()==pid and not failed.is_set()and now()-epoch<9000*10**9
  guard.checkweights()
  for server in ss:server.validate()
 def emit(slot,record):
  key=slot[0];out=O/key;out.mkdir(mode=0o700);sync(O);rel,state,cfg,row=item(slot,cs);assert row==record;begin=now();calls=[];marks=[]
  def send(step,raw):
   nonlocal active
   i=len(calls);assert key in TARGET and i<4 and step==p.STEPS[i] and not active and len(ledger)<8;bound=budget(cs,i,raw);assert i or bound==row['w1'];assert bound['request']not in seen and sum(x['max_tokens']for x in ledger)+bound['max_tokens']<=20480;gate();at=now();prefix='W'+str(i+1);info=dict(bound,ordinal=i+1,slot=key,at=at,plan=lock);signed=seal(out/(prefix+'.start'),info);seen.add(bound['request']);ledger.append(info);active=dict(slot=key,step=step,start=signed,request=bound['request']);meta={};result=None;complete=False
   try:
    assert not failed.is_set()and os.getppid()==pid;result=fw._local(cfg,bound['role'],raw,raw_content=True,transport_meta=meta);assert meta['http_status']==200 and result['finish']=='stop';value=J(result['value']);assert type(value)is dict and 0<result['prompt']<=bound['render_bytes']+1024 and 0<result['completion']<=bound['max_tokens'];response=dict(result,model=bound['model'],value=value,status=200);gate();complete=True
   finally:
    rec=dict(active,status=meta.get('http_status'),elapsed=(now()-at)/1e9,complete=complete,finish=None,prompt=None,completion=None)
    if type(result)is dict:
     for k in ('prompt','completion'):
      if type(result.get(k))is int:rec[k]=result[k]
     if result.get('finish') in ('stop','length','content_filter','tool_calls'):rec['finish']=result['finish']
    receipt=seal(out/(prefix+'.receipt'),rec);marks.append(dict(start=signed,receipt=receipt));calls.append(rec)
    if not complete:failed.set()
   active=None;return response
  if key not in TARGET:
   summary=noop(rel,state,cfg,row);assert not calls;files={};action='shared'
  else:
   gate();r=p.run(release=rel,trace=state,option=p.OPTIONS[0],science=t.pg,cfg=cfg,expected_w1_sha256=row['guided'],transport=send);gate();summary=r.summary;assert not summary['noop']and len(r.attempts)==len(calls)==summary['attempts'] and 2<=len(calls)<=4 and summary['export_sha256']==H(r.answer_bytes)and p.digest(r.trace)==summary['trace_sha256']and p.digest(list(r.attempts))==summary['attempts_sha256']
   for i,(x,y)in enumerate(zip(calls,r.attempts)):
    assert y['valid']and x['complete']and all(x[k]==y[k]for k in ('step','request','finish','prompt','completion','status'));assert J(read(out/('W%d.receipt'%(i+1)),marks[i]['receipt']))==x;read(out/('W%d.start'%(i+1)),marks[i]['start'])
   assert summary['prompt']==sum(i['prompt']for i in calls)and summary['completion']==sum(i['completion']for i in calls);a=J(r.answer_bytes);assert a['sentences']and a['references']and a['metadata']['info_need']==state['question'];files={'trace.json':seal(out/'trace.json',r.trace),'answers.jsonl':put(out/'answers.jsonl',r.answer_bytes),'bill.json':seal(out/'bill.json',dict(attempts=r.attempts,receipts=marks))};action='new'
  assert not failed.is_set() and not active;elapsed=(now()-begin)/1e9;done[key]=seal(out/'settled.lock',dict(plan=lock,slot=key,action=action,source=slot[2],files=files,summary=summary,elapsed=elapsed));print('slot',key,action,done[key],len(calls),round(elapsed,3),flush=True)
 try:
  with cf.ThreadPoolExecutor(2)as pool:
   try:
    cs=codecs();sys.addaudithook(limit_net)
    with open(os.devnull,'w')as sink,contextlib.redirect_stdout(sink),contextlib.redirect_stderr(sink):ready=start_servers(pool,ss)
    ready_pin=seal(O/'boot.json',ready);print('ready',ready,flush=True);gate();schedule=J(read(Q/'freeze.lock',lock))['rows']
    for slot,rec in zip(slots,schedule,strict=True):gate();emit(slot,rec)
    gate();assert len(done)==8 and len(ledger)==len(seen);finished=now()
   finally:closed=close_servers(pool,ss)
  assert not failed.is_set();last=seal(O/'results.lock',dict(plan=lock,pins=done,calls=len(ledger),boot=ready_pin,closed=closed,through_last_ns=finished-epoch));print('result',last,flush=True);return 0
 except BaseException as e:
  failed.set();reason=str(e)if type(e)is p.Abort else type(e).__name__;tb=e.__traceback__;locations=[]
  while tb:locations.append([P(tb.tb_frame.f_code.co_filename).name,tb.tb_lineno]);tb=tb.tb_next
  fail=seal(O/'failure.lock',dict(pins=done,attempts=len(ledger),active=active,reason=reason,locations=locations));print('terminal failure',fail,reason,locations,flush=True);return 1

def launch(pin,epoch):
 frozen=J(read(Q/'freeze.lock',pin));assert frozen['runner']==H(P(__file__).read_bytes())and not os.path.lexists(O);assert 1798203300<=time.time()<1798235000
 res=__import__('subprocess').check_output([str(V),'-IBu',str(P(__file__).resolve()),'compare',pin],timeout=150);assert res==b'OK\n';hw=owner.hardware();ss=[guard.Server(i)for i in range(2)];assert [s.model for s in ss]==list(p.MODELS)and all(s.args[s.args.index('--context-length')+1]=='32768'for s in ss)
 with contextlib.ExitStack()as st:
  for s in ss:s.lock(st)
  assert threading.active_count()==1 and 'torch'not in sys.modules and ss[0].uid!=ss[1].uid;guard.checkweights();read(Q/'freeze.lock',pin);O.mkdir(mode=0o700);sync(Q);entry=seal(O/'entry.json',dict(plan=pin,hardware=hw,epoch=epoch,at=time.time()));print('entry',entry,flush=True);parent=os.getpid();kid=None;status=None
  def signal_child(sig,frame):
   if kid and os.getpid()==parent:
    try:os.kill(kid,signal.SIGTERM)
    except ProcessLookupError:pass
  prior={s:signal.signal(s,signal_child)for s in (signal.SIGTERM,signal.SIGHUP,signal.SIGINT)}
  try:
   sys.stdout.flush();sys.stderr.flush();kid=os.fork()
   if not kid:
    rc=1
    try:rc=run_child(parent,ss,pin,epoch)
    finally:os._exit(rc)
   _,status=os.waitpid(kid,0);kid=None
  finally:
   for s,h in prior.items():signal.signal(s,h)
   first=[]
   for s in ss:
    try:s.guard_lock();assert guard.idle(s.i)==s.uid;first.append(True)
    except BaseException:first.append(False)
   rc=os.waitstatus_to_exitcode(status) if status is not None else None;seal(O/'first_idle.json',dict(first=first,rc=rc))
 closed=all(s.fd.closed for s in ss);art={n:H((O/n).read_bytes())for n in ('entry.json','boot.json','results.lock','failure.lock','closed.json','first_idle.json')if (O/n).is_file()};release=seal(O/'release.json',dict(files=art,plan=pin,rc=rc,locks_closed=closed,first=first,elapsed=(now()-epoch)/1e9));print('release',release,rc,first,closed,flush=True);assert rc==0 and all(first)and closed and 'results.lock'in art and 'failure.lock'not in art
if __name__=='__main__':
 start=now();mode,dd=sys.argv[1:];assert not os.path.lexists(O);root()
 if mode=='freeze':
  read(P(__file__).resolve(),dd);z=plan();print([(x['slot'],x['delta'],x['w1']['estimated'])for x in z['rows']]);print('frozen',seal(Q/'freeze.lock',z))
 elif mode=='compare':assert wire(plan())==read(Q/'freeze.lock',dd);print('OK')
 elif mode=='once-only-00':launch(dd,start)
 else:raise ValueError('unrecognized command')
