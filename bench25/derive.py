"""Offline plan: gate unchanged, two relevant questions only, adjudicate after release."""
import ast,hashlib,json,os,sys,subprocess as sp
from pathlib import Path as P
os.umask(0o077);R=P.cwd();D=R.parent.parent;N='qmap-reg-b12-25';Q=D/(N+'-00');A=D/'qmap-local-b-25-00';S=D/'clinical-qmap-reglink-25';B='18bc7b7c4fe8288cf565bd37b4ffb7e4deddea7b';V='f0e5bee9fc9298adf82d788eff19d0575e6a951b';H=lambda b:hashlib.sha256(b).hexdigest();git=lambda *a:sp.check_output(['git','--no-replace-objects','--no-optional-locks',*a]);orig=lambda f:git('show',B+':bench25/'+f)
assert R==P(__file__).resolve().parent==P.home()/'MedHarnessCompute'/N/'bench25'and __debug__ and sys.flags.isolated and not any(os.path.lexists(Q/x)for x in ('run-r2','r2-first'))and Q.resolve()==Q
assert git('rev-parse','HEAD').decode().strip()==B and H(orig('plan.json'))=='96ace433c6a4e7576554f730e84a217904e11f566d19d5eb2ef55be05402e6d5';v=json.loads(orig('plan.json'));assert git('-C',S,'rev-parse','HEAD','HEAD^').decode().splitlines()==[V,v['code']]
assert git('diff','--name-only',v['code'],V).decode().splitlines()==['clinical_qmap_v12.md','medharness/study_binding.py','tests/test_qmap_registry.py'];assert H((S/'medharness/study_binding.py').read_bytes())=='bdbc8777fd5ba1e18b71c3e6844aab1cebf7c8c28e494e6ee67e25ffe310c053'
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
 for a,b in [('qmap-local-b-25',N),('clinical-qmap-attribution-25',S.name),(v['code'],V),(H(orig('README.md')),H((R/'README.md').read_bytes()))]:s=s.replace(a,b)
 return s
def once(s,a,b):assert s.count(a)==1,(a,s.count(a));return s.replace(a,b)
s=once(derive('quality.py'),"'clinical_qmap_v11.md', ","'clinical_qmap_v11.md', 'clinical_qmap_v12.md', ");s=once(s,"'tests/test_clinical_qmap.py']","'tests/test_clinical_qmap.py', 'tests/test_qmap_registry.py']");qids=v['order'];assert qids==['W14_EXT_01','W17_EXT_02','W12_EXT_11','W16_EXT_06'];s=once(s,'IDS='+repr(tuple(qids)),'MANIFEST_IDS='+repr(tuple(qids))+'\nIDS=MANIFEST_IDS[:2]');s=once(s,"list(IDS)==list(m['lines'])","list(MANIFEST_IDS)==list(m['lines'])");s=once(s,'zip(IDS,qs,strict=True)','zip(MANIFEST_IDS,qs,strict=True)');s=once(s,'    return rows\n','    return {qid:rows[qid] for qid in IDS}\n');change('quality.py',s.encode());change('test06.py',derive('test06.py').encode());raw=sp.check_output([str(P.home()/'MedicalHarness/.venv/bin/python'),'-IBu','quality.py','plan']);plan=json.loads(raw)
assert {k for k in v if v[k]!=plan[k]}=={'version','config','out','code','source','files','order','slots'};assert set(v['files'])==set(plan['files'])and [k for k in v['files']if v['files'][k]!=plan['files'][k]]==['quality.py'];assert plan['code']==V and plan['out']==str(Q/'r2-first') and plan['config']==H((A/'r2-first/config.toml').read_bytes().replace(b'clinical-qmap-attribution-25',S.name.encode())) and H((A/'r2-first/config.toml').read_bytes())==v['config'];assert plan['order']==qids[:2] and plan['slots']==v['slots'][:2];change('plan.json',raw);manifest=''.join(H((R/n).read_bytes())+'  '+n+'\n' for n in sorted([*plan['files'],'plan.json','README.md','test06.py'])).encode();change('SHA256SUMS',manifest)
s=derive('owner25.py').replace(v['config'],plan['config']).replace('LOCALMAP_B_','REGMAP_').replace('once-localmap-b','once-regmap').replace('1798233900<=time.time()<1798244400','1798241700<=time.time()<1798250000');assert s.count(repr(qids))==2;s=s.replace(repr(qids),repr(qids[:2])).replace("['order']==plan['order']","['order'][:2]==plan['order']");s=once(s," assert os.environ['REGMAP_OWNER_SHA']",''' last=D/'qmap-local-b-25-00';final=json.loads(locked(last/'L1B-final.json','591928254570652a847f97311901a7aa923b76d8fd2ac575d82d4f9af428d8e9'))
 assert final['all_valid']==4 and final['base']=='f29b209cd1f5ef7d295af68debf79fb094ed0044' and final['internal_release'] and final['resolved']==plan['resolved'] and final['order'][:2]==plan['order'] and not final['usage']['unknown']
 term=json.loads(locked(last/'run-r2/settled.json',final['settlement']));rel=json.loads(locked(last/'r2-first/release.json',term['files']['release.json']));first=json.loads(locked(last/'r2-first/first_idle.json',term['files']['first_idle.json']));hw=json.loads(locked(last/'post-B.json','f5c1b44e25cad64ea55fba0cffbfccbb4c342c90cb1b159de53fe8adf4095c11'))
 assert rel['rc']==first['rc']==term['rc']==0 and rel['locks_closed']and rel['first_idle']==first['first']and first['audit']['ok']and [v['ok']for v in first['first']]==[True,True]
 assert hw['settlement']==final['settlement']and hw['hardware']['ports']==4 and hw['hardware']['locks']==2 and all(len(x['reads'])==2 for x in final['slots'].values())
 assert os.environ['REGMAP_OWNER_SHA']''');ast.parse(s);change('owner25.py',s.encode());print(plan['version'],plan['config'],plan['resolved'],plan['order'],'plan',H(raw),'manifest',H(manifest),'owner',H(s.encode()))
