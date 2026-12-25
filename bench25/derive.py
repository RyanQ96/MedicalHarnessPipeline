"""Derive the question-conditioned experiment from a frozen supervisor and A inputs, offline."""
import os,sys,hashlib,json,subprocess as sp,ast
from pathlib import Path as P
os.umask(0o077)
R=P.cwd();D=R.parent.parent;Q=D/'cmp25-qmap-a-00';A=D/'cmp25-r2-00';W=D/'clinical-qmap-v1-25';PR=D/'cmp25-retain2-00'
assert R==P(__file__).resolve().parent==P.home()/'MedHarnessCompute/cmp25-qmap-a/bench25' and __debug__ and not (Q/'r2-first').exists() and not (Q/'run-r2').exists()
H=lambda b:hashlib.sha256(b).hexdigest();J=json.loads
base='105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d';sci='6b97ebab8496dd09f46c5ca4651208ebfe624255';parent='6837fdc530c2d0ffe9a97bbebae804ae143894ab';ctrl='e47f7110998ef9b4905db33381edc16279ea02bd'
git=lambda r,*a:sp.check_output(['git','--no-optional-locks','--no-replace-objects','-C',r,*a]);orig=lambda f,rev=parent:git(R,'show',rev+':bench25/'+f)
assert git(W,'rev-parse','HEAD').decode().strip()==sci and git(W,'rev-parse','HEAD^').decode().strip()==base
assert git(R,'rev-parse','HEAD').decode().strip()==parent
files=['clinical_qmap_v1.md','medharness/scope_synthesis.py','medharness/study_binding.py','tests/test_clinical_qmap.py'];assert git(W,'diff','--name-only',base,sci).decode().splitlines()==files
def pin(p,h):
 b=p.read_bytes();assert H(b)==h and p.resolve()==p;return b
def fresh(f,b):
 p=Q/f
 if not p.exists():p.open('xb').write(b);p.chmod(0o400)
 assert p.resolve()==p and p.read_bytes()==b
 return H(b)
def derive(f,b):
 p=R/f;assert p.resolve()==p and p.read_bytes()in (orig(f),b),f
 if p.read_bytes()!=b:
  tmp=R/(f+'.derive');tmp.open('xb').write(b);os.replace(tmp,p)
def one(s,a,b):assert s.count(a)==1,(a,s.count(a));return s.replace(a,b)
old=J(orig('plan.json'));control=J(orig('plan.json',ctrl));ids=('W12_EXT_01','W16_EXT_03','W14_EXT_11','W17_EXT_07');order=list(ids[1:]+ids[:1]);assert order==control['order'];assert control['resolved']=='853149d8c5e68e29f316b05dc311536fe198675a33e3bb46b1cfe373a88e0e2f'
for f,k in [('input.json','input'),('questions.jsonl','questions')]:fresh(f,pin(A/f,control[k]))
fresh('scope-assets00.json',pin(A/'scope-assets00.json','5149201392acc8ea196b86b71e8c5eb502b76b5677b50ed0e202c3db0afff87c'));fresh('unresolved.deny',pin(PR/'unresolved.deny','bb7b5a0179bdeda08f4bfd815381dd12a1c0942e4bf09925230dab1e0d57408d'))
for f in ('scripts/__init__.py','scripts/full_writer_meter.py','fixture25.py','billing.py'):assert (R/f).read_bytes()==orig(f)
derive('run06.py',orig('run06.py',ctrl));assert orig('run06.py',ctrl)==orig('run06.py').replace(b"tuple(plan['order'])==IDS,",b"tuple(plan['order'])==IDS[1:]+IDS[:1],")
def subst(f):
 t=orig(f).decode()
 for a,b in [('cmp25-retain2','cmp25-qmap-a'),('clinical-retain-report-25','clinical-qmap-v1-25'),(old['code'],sci),(H(orig('README.md')),H((R/'README.md').read_bytes())),(old['input'],control['input']),(old['questions'],control['questions'])]:t=t.replace(a,b)
 return t
s=subst('quality.py');s=one(s,"IDS=('W12_EXT_11',)","IDS="+repr(ids));s=one(s,'order=IDS,','order=IDS[1:]+IDS[:1],');s=one(s,"['clinical_retain_design.md', 'clinical_retain_synthetic.py', 'clinical_retain_v2_design.md', 'medharness/clinical_retain.py', 'medharness/report_reader.py', 'medharness/scope_synthesis.py']",repr(files));s=one(s,r'[report_reader]\nretain_clinical_report = true',r'[study_binding]\nquestion_conditioned = true');s=one(s,"cfg['report_reader']['retain_clinical_report']=True","cfg['study_binding']['question_conditioned']=True");ast.parse(s);derive('quality.py',s.encode());t=one(subst('test06.py'),"cfg['report_reader']['retain_clinical_report']","cfg['study_binding']['question_conditioned']");ast.parse(t);derive('test06.py',t.encode());raw=sp.check_output([str(P.home()/'MedicalHarness/.venv/bin/python'),'-IBu','quality.py','plan']);v=J(raw)
assert v['order']==order and v['slots']==control['slots'] and v['base']==base and v['code']==sci and v['resolved']!=control['resolved'] and v['files']['run06.py']==control['files']['run06.py']
for k in ('order','slots','questions','input','bounds','history','guard','assets','control','cwd'):assert v[k]==control[k],k
assert v['files']['billing.py']==old['files']['billing.py'];derive('plan.json',raw);manifest=''.join(H((R/n).read_bytes())+'  '+n+'\n'for n in sorted([*v['files'],'plan.json','README.md','test06.py'])).encode();derive('SHA256SUMS',manifest)
s=subst('owner25.py').replace(old['config'],v['config']).replace(old['resolved'],v['resolved']).replace('once-retain2','once-qmap-a').replace('RETAIN2_','QMAP_A_').replace('1798204400<=time.time()<1798235000','1798218600<=time.time()<1798236000');s=one(s,"assert plan['order']==['W12_EXT_11']","assert plan['order']=="+repr(order));s=one(s,"in plan['slots']]==['W12_EXT_11']","in plan['slots']]=="+repr(list(ids)));s=one(s," assert os.environ['QMAP_A_OWNER_SHA']",''' prior_a=D/'cmp25-r2-00';pr=D/'cmp25-retain2-00'
 baseline=json.loads(locked(prior_a/'R2A-final.json','c780d33b6ee726161bd65dee0da796d2e6b23c5037fa93093211e59cb00b63cc'))
 assert baseline['order']==plan['order'] and baseline['internal_release'] and baseline['all_valid']==4 and not baseline['usage']['unknown'] and baseline['base']==plan['base']
 locked(prior_a/'post-r2-after-exit.json','1b407f2e1cf64ca4ec3665eaa5b2060d54ed741144db685628d5802c2ed3cd3c')
 failed_run=json.loads(locked(pr/'run-r2/settled.json','9f6ec10528653c693670e6d31eb9eeb8ee2bfc550e3a77ecb791ad80e4b28552'))
 release=json.loads(locked(pr/'r2-first/release.json',failed_run['files']['release.json']))
 post_pr=json.loads(locked(pr/'post-retain2.json','4273bd16865e88d12c5a4e7b6d815d955852c5abaf87472508a9722cdf2259b3'))
 assert failed_run['rc']==1 and 'supervision_failed.json' in failed_run['files'] and release['locks_closed'] and [x['ok']for x in release['first_idle']]==[True,False] and post_pr['admitted'] is False and post_pr['hardware']['ports']==4
 assert os.environ['QMAP_A_OWNER_SHA']''');ast.parse(s);derive('owner25.py',s.encode());print('v1',v['order'],v['resolved'],'plan',H(raw),'manifest',H(manifest),'owner',H(s.encode()))
