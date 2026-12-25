"""Build the first independent QMap clinical B plan. Does not run the model."""
import os,sys,subprocess as sp,hashlib,json,ast
from pathlib import Path as P
os.umask(0o077)
R=P.cwd();D=R.parent.parent;A=D/'cmp25-qmap-a-00';B=D/'cmp25-r2b-00';Q=D/'qmap-release-guard-v1-00'
assert R==P(__file__).resolve().parent==P.home()/'MedHarnessCompute/qmap-release-guard-v1/bench25' and sys.flags.isolated and sys.dont_write_bytecode and __debug__
if not Q.exists():Q.mkdir(mode=0o700)
assert Q.resolve()==Q and not any(os.path.lexists(Q/x)for x in ('run-r2','r2-first'))
H=lambda b:hashlib.sha256(b).hexdigest();J=json.loads;parent='d833aa62fa4da3d7cdf3ef5e9c4373e7f313dda0';ctrl='fa3753b9f493cb2fe1ff53ec085ea0ade0f9d261'
git=lambda *a:sp.check_output(['git','--no-optional-locks','--no-replace-objects','-C',R,*a]);orig=lambda f,rev=parent:git('show',rev+':bench25/'+f)
assert git('rev-parse','HEAD').decode().strip()==parent
qmap=J(orig('plan.json'));control=J(orig('plan.json',ctrl));ids=control['order'];assert ids==['W14_EXT_01','W17_EXT_02','W12_EXT_11','W16_EXT_06'];assert control['code']==qmap['base']and qmap['code']=='6b97ebab8496dd09f46c5ca4651208ebfe624255'
assert H(orig('plan.json'))=='fa93ee1130b4632216a63a8ecf9a2ed650d9c1a5c654a21b983ab8b7f26dc5c0' and H(orig('plan.json',ctrl))=='e1bf2e84f3c9f22d41d0d82000759204a7b24b00187011e8aae4bed5260872d9'
def copy(f,root,h):
 p=root/f;b=p.read_bytes();assert p==p.resolve() and H(b)==h
 t=Q/f
 if not t.exists():t.open('xb').write(b);t.chmod(0o400)
 assert t.resolve()==t and t.read_bytes()==b
copy('input.json',B,control['input']);copy('questions.jsonl',B,control['questions']);copy('unresolved.deny',A,'bb7b5a0179bdeda08f4bfd815381dd12a1c0942e4bf09925230dab1e0d57408d');copy('scope-assets00.json',B,'5149201392acc8ea196b86b71e8c5eb502b76b5677b50ed0e202c3db0afff87c')
def derive(f,b):
 p=R/f;assert p.resolve()==p and p.read_bytes()in (orig(f),b),f
 if p.read_bytes()!=b:
  t=R/(f+'.derive');t.open('xb').write(b);os.replace(t,p)
def once(s,a,b):assert s.count(a)==1,(a,s.count(a));return s.replace(a,b)
def changed(f):
 t=orig(f).decode()
 for a,b in [('cmp25-qmap-a','qmap-release-guard-v1'),(H(orig('README.md')),H((R/'README.md').read_bytes())),(qmap['questions'],control['questions']),(qmap['input'],control['input'])]:t=t.replace(a,b)
 return t
for f in ('scripts/__init__.py','scripts/full_writer_meter.py','fixture25.py','billing.py'):assert (R/f).read_bytes()==orig(f)
run=orig('run06.py',ctrl);curr=(R/'run06.py').read_bytes();assert run[:run.index(b'def post(')]==curr[:curr.index(b'def post(')] and run[run.index(b'def launch('):]==curr[curr.index(b'def launch('):]
qa=[z['qid']for z in qmap['slots']];s=changed('quality.py');s=once(s,repr(tuple(qa)),repr(tuple(ids)));s=once(s,'order=IDS[1:]+IDS[:1]','order=IDS');ast.parse(s);derive('quality.py',s.encode());raw=sp.check_output([str(P.home()/'MedicalHarness/.venv/bin/python'),'-IBu','quality.py','plan']);v=J(raw)
for k in ('order','questions','input','slots','cwd','assets','bounds','history','control','guard'):assert v[k]==control[k],k
for k in ('code','source','base','resolved','config','bounds','guard','assets','history','control','cwd'):assert v[k]==qmap[k],k
assert v['out']==str(Q/'r2-first') and v['version']=='clinical/qmap-release-guard-v1-v1';derive('plan.json',raw);manifest=''.join(H((R/n).read_bytes())+'  '+n+'\n' for n in sorted([*v['files'],'plan.json','README.md','test06.py'])).encode();derive('SHA256SUMS',manifest)
s=changed('owner25.py');s=once(s,repr(qa),repr(ids));s=once(s,"assert plan['order']=="+repr(qmap['order']),"assert plan['order']=="+repr(ids));s=once(s,"baseline['order']==plan['order']","baseline['order']=="+repr(qmap['order'])+" and report['order']==plan['order']");s=s.replace('QMAP_A_','QMAP_B_').replace('once-qmap-a','once-qmap-b').replace('1798218600<=time.time()<1798236000','1798226000<=time.time()<1798233600');s=once(s," assert os.environ['QMAP_B_OWNER_SHA']",''' qa=D/'cmp25-qmap-a-00'
 settled=json.loads(locked(qa/'run-r2/settled.json','0a379c80faf99af230617d8f529f8682941f9442a1867625f39922a18ac98304'))
 rel=json.loads(locked(qa/'r2-first/release.json',settled['files']['release.json']))
 hw=json.loads(locked(qa/'post-qmap-a.json','5ba223b729563dabdda560cad1e90c65519b1135a1d5e773cf415e619f3a40db'))
 diag=json.loads(locked(qa/'diagnostic-qmap-a.json','d48d9db9884f5aee10c55259f2d56d563ba537579023c868b15241b90f646029'))
 assert not diag['admitted'] and not diag['score_permitted'] and hw['admitted'] is False and hw['hardware']['locks']==2 and hw['hardware']['ports']==4
 assert settled['rc']==1 and 'supervision_failed.json' in settled['files'] and rel['rc']==0 and rel['locks_closed'] and [x['ok']for x in rel['first_idle']]==[False,False]
 assert set(plan['order']).isdisjoint(baseline['order']) and report['base']==plan['base'] and report['all_valid']==4
 assert os.environ['QMAP_B_OWNER_SHA']''');assert 'once-qmap-a' not in s;ast.parse(s);derive('owner25.py',s.encode());print('first B',ids,'version',v['code'],'plan',H(raw),'manifest',H(manifest),'owner',H(s.encode()))
