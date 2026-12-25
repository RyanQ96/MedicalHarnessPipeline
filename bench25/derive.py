"""Offline derivation only. New gated experiment, fresh ownership roots. Never run the parent."""
from pathlib import Path as P
import hashlib,json,subprocess as sp,os,sys,ast
os.umask(0o077);R=P.cwd();D=R.parent.parent;N='qmap-local-b-25';Q=D/(N+'-00');A=D/'qmap-release-guard-v1-00';S=D/'clinical-qmap-attribution-25';B='7baa390ac5776142c5cc152fd317119b30a722f0';V='f29b209cd1f5ef7d295af68debf79fb094ed0044';H=lambda b:hashlib.sha256(b).hexdigest();git=lambda *a:sp.check_output(['git','--no-replace-objects','--no-optional-locks',*a]);orig=lambda f:git('show',B+':bench25/'+f)
assert R==P(__file__).resolve().parent==P.home()/'MedHarnessCompute'/N/'bench25'and __debug__ and sys.flags.isolated and not any(os.path.lexists(Q/x)for x in ('run-r2','r2-first'))and Q.resolve()==Q
assert git('rev-parse','HEAD').decode().strip()==B and H(orig('plan.json'))=='6549395abfe940dfbbf50c7c04c4e53c4516d5ea67f3f568d6768064e38ebcc1';v=json.loads(orig('plan.json'));assert git('-C',S,'rev-parse','HEAD','HEAD^').decode().splitlines()==[V,v['code']]
assert git('diff','--name-only',v['code'],V).decode().splitlines()==['clinical_qmap_v11.md','medharness/study_binding.py']
def parse(tag):
 m=ast.parse(git('show',tag+':medharness/study_binding.py'));node,=[n for n in m.body if isinstance(n,ast.Assign)and n.targets[0].id=='_QUESTION_MAP'];m.body.remove(node);return ast.dump(m),H(node.value.value.encode())
a,b=parse(v['code']);c,d=parse(V);assert a==c and b!=d and d=='08c6f8d8e5ea3bb9e0a27ebfd268dac91f9b4dee96e4c88e9caa6641f14b048e'
for f,h in [('input.json',v['input']),('questions.jsonl',v['questions']),('unresolved.deny','bb7b5a0179bdeda08f4bfd815381dd12a1c0942e4bf09925230dab1e0d57408d'),('scope-assets00.json','5149201392acc8ea196b86b71e8c5eb502b76b5677b50ed0e202c3db0afff87c')]:
 p=A/f;t=Q/f;raw=p.read_bytes();assert p==p.resolve()and H(raw)==h
 if not t.exists():t.open('xb').write(raw);t.chmod(0o400)
 assert t.resolve()==t and t.read_bytes()==raw
for f in ('scripts/__init__.py','scripts/full_writer_meter.py','fixture25.py','billing.py','run06.py'):assert orig(f)==(R/f).read_bytes()
def change(f,b):
 p=R/f;assert p==p.resolve()and p.read_bytes()in(orig(f),b),f
 if b!=p.read_bytes():
  t=R/(f+'.next');t.open('xb').write(b);os.replace(t,p)
def derive(f):
 s=orig(f).decode()
 for a,b in [('qmap-release-guard-v1',N),('clinical-qmap-v1-25',S.name),(v['code'],V),(H(orig('README.md')),H((R/'README.md').read_bytes()))]:s=s.replace(a,b)
 return s
def once(s,a,b):assert s.count(a)==1,(a,s.count(a));return s.replace(a,b)
s=once(derive('quality.py'),"['clinical_qmap_v1.md', ","['clinical_qmap_v1.md', 'clinical_qmap_v11.md', ");change('quality.py',s.encode());change('test06.py',derive('test06.py').encode());raw=sp.check_output([str(P.home()/'MedicalHarness/.venv/bin/python'),'-IBu','quality.py','plan']);plan=json.loads(raw)
assert {k for k in v if v[k]!=plan[k]}=={'version','config','out','code','source','files'};assert set(v['files'])==set(plan['files'])and [k for k in v['files']if v['files'][k]!=plan['files'][k]]==['quality.py'];assert plan['code']==V and plan['out']==str(Q/'r2-first') and plan['config']==H((A/'r2-first/config.toml').read_bytes().replace(b'clinical-qmap-v1-25',S.name.encode())) and H((A/'r2-first/config.toml').read_bytes())==v['config'];change('plan.json',raw);manifest=''.join(H((R/n).read_bytes())+'  '+n+'\n' for n in sorted([*plan['files'],'plan.json','README.md','test06.py'])).encode();change('SHA256SUMS',manifest)
s=derive('owner25.py').replace(v['config'],plan['config']).replace('QMAP_B_','LOCALMAP_B_').replace('once-qmap-b','once-localmap-b').replace('1798226000<=time.time()<1798233600','1798233900<=time.time()<1798244400');s=once(s," assert os.environ['LOCALMAP_B_OWNER_SHA']",''' prev=D/'qmap-release-guard-v1-00'
 r=json.loads(locked(prev/'V1B-final.json','fca9617d1fd8cc687079af555bbc8926b517475c8365427e49d7ea1120f9b5d7'))
 x=json.loads(locked(prev/'run-r2/settled.json',r['settlement']));fw=json.loads(locked(prev/'r2-first/first_idle.json',x['files']['first_idle.json']));release=json.loads(locked(prev/'r2-first/release.json',x['files']['release.json']));end=json.loads(locked(prev/'post-B.json','b6ccd6cbfc004b98514b22a2d94272c0d4877f2b682c6a1525c211f1c8fe348a'))
 assert r['all_valid']==4 and r['base']=='6b97ebab8496dd09f46c5ca4651208ebfe624255' and r['internal_release'] and r['resolved']==plan['resolved'] and r['order']==plan['order'] and not r['usage']['unknown']
 assert x['rc']==release['rc']==fw['rc']==0 and fw['audit']['ok'] and release['locks_closed'] and release['first_idle']==fw['first'] and [z['ok']for z in fw['first']]==[True,True]
 assert end['settlement']==r['settlement']and end['hardware']['locks']==2 and end['hardware']['ports']==4
 for k,z in r['slots'].items():
  assert len(json.loads(locked(prev/('V1B'+k+'.counts.json'),z['counts_sha']))['rows'])==2 and not z['writer_fallback'] and not z['scope_fallback']
 assert os.environ['LOCALMAP_B_OWNER_SHA']''');ast.parse(s);change('owner25.py',s.encode());print(plan['version'],plan['config'],plan['resolved'],'plan',H(raw),'manifest',H(manifest),'owner',H(s.encode()))
