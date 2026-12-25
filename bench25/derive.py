"""Build an independent B package from the unchanged, committed CMP25 A template. Never import service, guard, question content or evaluator."""
from pathlib import Path as P
import os,json,sys,hashlib,subprocess as sp,difflib
R=P(__file__).resolve().parent;D=R.parent.parent;A=D/'cmp25-devb-00';H=lambda b:hashlib.sha256(b).hexdigest();os.umask(0o077)
sci='6b5c4c1033c2378a0538d5bef91f7c047e24b73f';bench='1695e7caa953d125c5feb040d606e2a2ad6ba916';assert R==P.cwd() and R==D/'baseline-devb-1225/bench25' and R==R.resolve() and sys.dont_write_bytecode and __debug__
def original(n):return sp.check_output(['git','--no-optional-locks','--no-replace-objects','show',bench+':bench25/'+n])
def derived(n,b):
 p=R/n;old=original(n);assert p.is_file()and p.resolve()==p and p.read_bytes()in (old,b)
 if p.read_bytes()!=b:
  tmp=p.with_name(n+'.generated');tmp.open('xb').write(b);os.replace(tmp,p)
assert (A/'input.json').is_file() and H((A/'input.json').read_bytes())=='33cae27f5874c16e87fbcb05e257b52790451a9fb49f949b42159e0c95c3b5f6'
for n in ('run06.py','test06.py','billing.py','fixture25.py','scripts/__init__.py','scripts/full_writer_meter.py'):assert (R/n).read_bytes()==original(n)
for n in ('quality.py','owner25.py'):
 s=original(n).decode()
 for a,b in [('baseline-cmp-1225','baseline-devb-1225'),('cmp25-00','cmp25-devb-00'),('350c4b17ee07da3705ceb4b15b5f3752c8800046352a68b3c0af2fdd2ff5b5b8',H((R/'README.md').read_bytes())),('1e90e31ee8ad1d94c9cf6474fc6dd6a078eef5ca9d2410b14abdea851edb98f3','33cae27f5874c16e87fbcb05e257b52790451a9fb49f949b42159e0c95c3b5f6'),('ba2ac64c767f4bd1c240d27871c392bc32cbfa1c4de9ca35acd5d4cd4b9c5b6b','af61450b0ec3db9b3dffd1b3606f3b6226f4299d49735229a901e0c6ff34b7a7'),("'W12_EXT_01','W16_EXT_03','W14_EXT_11','W17_EXT_07'","'W14_EXT_01','W17_EXT_02','W12_EXT_11','W16_EXT_06'")]:
  assert s.count(a)==1,a;s=s.replace(a,b)
 if n=='quality.py':s=s.replace('clinical/cmp25-b0-v1','clinical/cmp25-b0-devb-v1')
 else:
  s=s.replace('cmp25-cold-b0','cmp25-devb-cold-b0').replace('1798176667<=time.time()<1798183800','1798179209<=time.time()<1798210800')
  gate=''' # Require the single original A supervisor to be settled before any B hardware checks.
 a=D/'cmp25-00';log=a/'run-b0';out=a/'b0-first'
 locked(log/'entry.json','26d20085afb2de263f476b83ed09fd80492c61d205692fab16634f963fdf9d4b')
 final=json.loads((log/'settled.json').read_bytes());post=json.loads((log/'hardware.json').read_bytes())
 assert final['rc']==0 and post['weights']==38 and post['locks']==2 and post['ports']==4
 release=json.loads(locked(out/'release.json',final['files']['release.json']));assert release['locks_closed'] and release['rc']==0 and [x['ok']for x in release['first_idle']]==[True,True]
 assert not (out/'failure.lock').exists()and not (out/'supervision_failed.json').exists()
 results=json.loads(locked(out/'results.lock',final['files']['results.lock']));assert results['plan']=='6bfb31ba1353ea7615c9f34ce5485c1a6cdb339d99dc1b20bc9d2c645c550cde' and len(results['pins'])==4
'''
  s=s.replace(' return dict(plan=plan_h',gate+' return dict(plan=plan_h');assert s.count('supervisor to be settled')==1
 derived(n,s.encode())
raw=sp.check_output([str(P.home()/'MedicalHarness/.venv/bin/python'),'-IBu','quality.py','plan']);plan=json.loads(raw);control=json.loads(original('plan.json'));diffs={k for k in set(control)|set(plan)if plan.get(k)!=control.get(k)};assert diffs=={'input','questions','slots','out','version','files'} and [k for k,v in control['files'].items()if plan['files'][k]!=v]==['quality.py'] and control['code']==sci and control['history'] is False
derived('plan.json',raw);names=sorted([*plan['files'],'plan.json','README.md','test06.py']);manifest=''.join(H((R/n).read_bytes())+'  '+n+'\n'for n in names).encode();derived('SHA256SUMS',manifest);print('No inference. Only plan deltas:',sorted(diffs));print('plan',H(raw),'manifest',H(manifest),'owner',H((R/'owner25.py').read_bytes()))
