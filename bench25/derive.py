"""Build an independent B0.2 validation runner from A by membership-only changes. No launch."""
from pathlib import Path as P
import os,json,sys,hashlib,subprocess as sp,ast
R=P(__file__).resolve().parent;D=R.parent.parent;H=lambda b:hashlib.sha256(b).hexdigest();os.umask(0o077)
sci='105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d';bench='e47f7110998ef9b4905db33381edc16279ea02bd';assert R==P.cwd() and R==D/'cmp25-r2b/bench25' and R==R.resolve() and sys.dont_write_bytecode and __debug__
def original(n):return sp.check_output(['git','--no-optional-locks','--no-replace-objects','show',bench+':bench25/'+n])
def derived(n,b):
 p=R/n;old=original(n);assert p.is_file()and p.resolve()==p and p.read_bytes()in (old,b),n
 if p.read_bytes()!=b:
  tmp=p.with_name(n+'.generated');tmp.open('xb').write(b);os.replace(tmp,p)
for n in ('billing.py','test06.py','fixture25.py','scripts/__init__.py','scripts/full_writer_meter.py'):assert (R/n).read_bytes()==original(n)
for n in ('quality.py','owner25.py','run06.py'):
 s=original(n).decode()
 for a,b in [('cmp25-r2','cmp25-r2b'),(H(original('README.md')),H((R/'README.md').read_bytes())),('1e90e31ee8ad1d94c9cf6474fc6dd6a078eef5ca9d2410b14abdea851edb98f3','33cae27f5874c16e87fbcb05e257b52790451a9fb49f949b42159e0c95c3b5f6'),('ba2ac64c767f4bd1c240d27871c392bc32cbfa1c4de9ca35acd5d4cd4b9c5b6b','af61450b0ec3db9b3dffd1b3606f3b6226f4299d49735229a901e0c6ff34b7a7'),("'W12_EXT_01','W16_EXT_03','W14_EXT_11','W17_EXT_07'","'W14_EXT_01','W17_EXT_02','W12_EXT_11','W16_EXT_06'"),("'W16_EXT_03','W14_EXT_11','W17_EXT_07','W12_EXT_01'","'W14_EXT_01','W17_EXT_02','W12_EXT_11','W16_EXT_06'"),('IDS[1:]+IDS[:1]','IDS')]:s=s.replace(a,b)
 if n=='owner25.py':
  s=s.replace('cmp25-cold-r2','cmp25-cold-r2b').replace('1798183183<=time.time()<1798194600','1798186100<=time.time()<1798225200')
  gate=''' group_a=D/'cmp25-r2-00'
 handoff=json.loads(locked(A/'A-handoff.json',os.environ['CMP25_A_HANDOFF_SHA']))
 locked(group_a/'run-r2/entry.json','6ef66d0ab6e500abdb1c59a713844ade82a2cf0bb08cb7abd940137957450906')
 end=json.loads(locked(group_a/'run-r2/settled.json',handoff['settlement']))
 assert handoff['owner']==ID and handoff['unknown']==0 and handoff['decision']=='independent-B-only' and end['rc']==0
 x=group_a/'r2-first';closing=json.loads(locked(x/'release.json',end['files']['release.json']));assert closing['rc']==0 and closing['locks_closed'] and [z['ok']for z in closing['first_idle']]==[True,True]
 closed=json.loads(locked(x/'closed.json',end['files']['closed.json']))['services'];assert len(closed)==2 and all(s['closed']for s in closed)
 result=json.loads(locked(x/'results.lock',end['files']['results.lock']));assert result['plan']=='7ec044a530704a9a4fced74990ade9a9da7e52a684682a42d05ac610b5c34896' and len(result['pins'])==4
 for k,v in result['pins'].items():
  assert k in ('W16_EXT_03','W14_EXT_11','W17_EXT_07','W12_EXT_01')
  released_case=json.loads(locked(x/k/'public/settled.lock',v));assert released_case['usage']['unknown']==0 and released_case['plan']==result['plan']
 assert not (x/'failure.lock').exists() and not (x/'supervision_failed.json').exists()
'''
  s=s.replace(' return dict(plan=plan_h',gate+' return dict(plan=plan_h');assert 'CMP25_A_HANDOFF_SHA' in s
 ast.parse(s);derived(n,s.encode())
raw=sp.check_output([str(P.home()/'MedicalHarness/.venv/bin/python'),'-IBu','quality.py','plan']);plan=json.loads(raw);control=json.loads(original('plan.json'));diffs={k for k in set(control)|set(plan)if plan.get(k)!=control.get(k)};assert diffs=={'input','questions','slots','order','out','version','files'} and {k for k,v in control['files'].items()if plan['files'][k]!=v}=={'quality.py','run06.py'} and plan['code']==sci and plan['history'] is False and plan['order']==['W14_EXT_01','W17_EXT_02','W12_EXT_11','W16_EXT_06']
print('only changes',sorted(diffs));derived('plan.json',raw);names=sorted([*plan['files'],'plan.json','README.md','test06.py']);manifest=''.join(H((R/n).read_bytes())+'  '+n+'\n'for n in names).encode();derived('SHA256SUMS',manifest);print('plan',H(raw),'manifest',H(manifest),'config',plan['config'],'resolved',plan['resolved'])
