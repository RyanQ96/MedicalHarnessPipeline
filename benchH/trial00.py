"""Owner 00. No service, socket, hardware check or released example. Fictional IO failure drills."""
from pathlib import Path as P
import os,sys,json,hashlib,tempfile,types,contextlib,io,copy
from unittest.mock import patch
sys.path.insert(0,str(P.cwd()));import runner as g
g.root();sys.addaudithook(g.t.offline)
a=g.read(g.D/'cmp25-w1-paired-offline/test_cpu.py','a6a823995141e76d3e760851d1ae9bcd0da104f03d2bf8b456f4a43024510347').decode().splitlines(keepends=True)
ns={'mh':sys.modules['medharness'],'json':json,'STEPS':g.p.STEPS,'p':g.t.api.p,'deepcopy':copy.deepcopy};exec(compile(''.join(a[180:242]+a[267:315]),'<fiction>','exec'),ns)
assert g.t.api.validator.__module__=='jsonschema.validators'
class Fake:
 def __init__(self,i):self.tag='fixture'+str(i);self.p=None
 def start(self):return dict(role=self.tag,gpu=-1,model='fiction',seconds=1)
 def close(self):return dict(rc=0)
 def validate(self):pass
class Conn:
 def __init__(self,host,port,*,timeout):assert host=='127.0.0.1'and port in(32571,32572)and timeout==900;self.status=200
 def request(self,method,path,raw,headers):
  assert method=='POST' and path=='/v1/chat/completions';self.step=g.p.STEPS[len(script.calls)];self.reply=script(self.step,raw)
  if self.step=='write':
   old=self.reply['value']['sentences'];joint=old.pop();choice=dict(decision='describe',uses=joint['uses'],text=joint['text'])
   if mode=='skip':choice={'decision':'skip'}
   if mode=='repeat':choice['uses']=['U1','U1']
   if mode=='backwards':choice['uses']=['U2','U1']
   if mode=='extra':old.append(joint)
   self.reply['value']=dict(relation=choice,sentences=old)
  if mode=='timeout' and self.step=='complete':raise TimeoutError
 def getresponse(self):
  if mode=='bad_status':self.status=503
  return self
 def read(self):
  r=self.reply;txt=json.dumps(r['value']);choice=dict(finish_reason=('length'if mode=='length' else 'stop'),message=dict(role='assistant',content=txt));model=r['model'];usage=dict(prompt_tokens=101,completion_tokens=17)
  if mode=='wrong_model':model='bad'
  if mode=='invalid':choice['message']['content']='{"a":1,"a":2}'
  if mode=='schema':choice['message']['content']='{}'
  if mode=='refusal':choice['message']['refusal']='refused'
  if mode=='overflow':usage['prompt_tokens']=32768
  return g.wire(dict(model=model,choices=[choice],usage=usage))
 def close(self):pass

def fake(slot,cs):
 s=ns['depot'](guide=slot[0] in g.TARGET);cfg=ns['config']()
 for i,k in enumerate(('llm','verifier')):cfg[k].update(base_url='http://127.0.0.1:'+str(32571+i),timeout=900)
 d=ns['project'](s);base,cand,_,_=g.p._w1(g.t.api,s,cfg['full_writer'],'pair_structure');assert (base!=cand)==(slot[0]in g.TARGET)
 rel=g.p.Release('tiles',g.p.CONTROL,g.p.digest(d),g.p.digest(d['events']),g.p.digest(cfg),g.H(base))
 return rel,d,cfg,dict(w1=g.budget(cs,0,cand),guided=g.H(cand))

def trial(mode,n,success):
 global script
 script=ns['Script'](veto=(1,2,3)if mode=='empty'else ());cs=g.codecs();slots=[(k,'tiles','fake')for k in ('X1','X2','X3','A4','X4','X5','X6','X7')];records=[fake(slot,cs)[-1]for slot in slots];orig=g.read
 def read(f,h):
  if f==g.Q/'freeze.lock':return g.wire(dict(rows=records))
  return orig(f,h)
 with tempfile.TemporaryDirectory(dir=g.Q) as d,patch.object(g,'slots',slots),patch.object(g,'O',P(d)),patch.object(g,'item',fake),patch.object(g,'read',read),patch.object(g.fw,'HTTPConnection',Conn),patch.object(g.guard,'checkweights',lambda:None),patch.object(g,'limit_net',lambda *a:None),patch.object(g,'codecs',lambda:cs),patch.object(g,'DENY',g.DENY|({records[3]['guided']} if mode=='deny' else set())):
  log=io.StringIO()
  with contextlib.redirect_stdout(log):rc=g.run_child(os.getppid(),[Fake(0),Fake(1)],'fake',g.now())
  assert len(script.calls)==n and (rc==0)==success,(mode,rc,len(script.calls),log.getvalue());s=P(d)/'A4';assert len(list(s.glob('*.start')))==n==len(list(s.glob('*.receipt')));assert (P(d)/'closed.json').is_file();assert (P(d)/'results.lock').exists()==(s/'settled.lock').exists()==(s/'answers.jsonl').exists()==success
  if not success:assert (P(d)/'failure.lock').exists() and not (P(d)/'X4').exists()
  else:
   report=json.loads((s/'settled.lock').read_bytes());assert report['summary']['fallback']==(mode=='empty')and report['summary']['attempts']==n;assert all(g.H((s/f).read_bytes())==h for f,h in report['files'].items());assert not (P(d)/'X1/answers.jsonl').exists()
  print(mode,rc,n,'ok')
for mode,n in [('skip',4),('repeat',1),('backwards',1),('extra',1),('valid',4),('empty',3),('timeout',2),('bad_status',1),('wrong_model',1),('length',1),('refusal',1),('invalid',1),('schema',1),('overflow',1),('deny',0)]:trial(mode,n,mode in('valid','empty','skip'))
