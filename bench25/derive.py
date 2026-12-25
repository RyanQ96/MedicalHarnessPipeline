"""Reproducibly derive CMP25 B0.1 from the frozen parent. Never launch services here."""
from pathlib import Path as P
import os,json,sys,hashlib,subprocess as sp,ast
R=P(__file__).resolve().parent;D=R.parent.parent;A=D/'cmp25-r1-00';H=lambda b:hashlib.sha256(b).hexdigest();os.umask(0o077)
sci='78b8fc5f783b520e14bb57b90065ab2a6a717dd0';base='6b5c4c1033c2378a0538d5bef91f7c047e24b73f';bench='1695e7caa953d125c5feb040d606e2a2ad6ba916';assert R==P.cwd() and R==D/'cmp25-r1/bench25' and R==R.resolve() and sys.dont_write_bytecode and __debug__
def original(n):return sp.check_output(['git','--no-optional-locks','--no-replace-objects','show',bench+':bench25/'+n])
def derived(n,b):
 p=R/n;old=original(n);assert p.is_file()and p.resolve()==p and p.read_bytes()in (old,b),n
 if p.read_bytes()!=b:
  tmp=p.with_name(n+'.generated');tmp.open('xb').write(b);os.replace(tmp,p)
for n in ('billing.py','fixture25.py','scripts/__init__.py','scripts/full_writer_meter.py'):assert (R/n).read_bytes()==original(n)
source=(D/'cmp25-memory-room/medharness/result_memory.py').read_bytes();old=sp.check_output(['git','show',base+':medharness/result_memory.py']);assert H(source)=='ad7ed8b9c9e55f70142513610b5e8ab5c55de6f612098c0ea27e60d950397b09' and ast.dump(ast.parse(source.replace(b'_SCHEMA, 3200)',b'_SCHEMA, 1600)')))==ast.dump(ast.parse(old))
for n in ('quality.py','owner25.py','test06.py','run06.py'):
 s=original(n).decode().replace('baseline-cmp-1225','cmp25-r1').replace('cmp25-00','cmp25-r1-00').replace('b0-first','r1-first').replace('run-b0','run-r1').replace('350c4b17ee07da3705ceb4b15b5f3752c8800046352a68b3c0af2fdd2ff5b5b8',H((R/'README.md').read_bytes()))
 if n=='quality.py':
  s=s.replace('iter-relations-complete-01','cmp25-memory-room').replace('clinical/cmp25-b0-v1','clinical/cmp25-r1-v1').replace("HEAD='"+base+"'","HEAD='"+sci+"'").replace("check(BASE==HEAD,'unexpected baseline')", "check(git('diff','--name-only',BASE,HEAD).decode().splitlines()==['medharness/result_memory.py','tests/test_cmp25_headroom.py'],'delta');read(W/'medharness/result_memory.py','ad7ed8b9c9e55f70142513610b5e8ab5c55de6f612098c0ea27e60d950397b09')").replace("slots=[dict(qid=q,line=sha(rows[q])) for q in IDS]","order=IDS[1:]+IDS[:1],slots=[dict(qid=q,line=sha(rows[q])) for q in IDS]")
 elif n=='run06.py':
  s=s.replace('for qid in IDS:',"check(tuple(plan['order'])==IDS[1:]+IDS[:1],'fixed order')\n                for qid in plan['order']:").replace('check(tuple(done)==IDS,','check(tuple(done)==tuple(plan[\'order\']),')
 elif n=='test06.py':s=s.replace('q.BASE==q.HEAD',"q.HEAD=='"+sci+"' and q.BASE=='"+base+"'")
 else:
  s=s.replace('cmp25-cold-b0','cmp25-cold-r1').replace('1798176667<=time.time()<1798183800','1798180389<=time.time()<1798192800').replace("plan['code']==plan['base']", "plan['code']=='"+sci+"' and plan['base']").replace('222497bde3a2aacf92b677653add505ceb9fa3b928e5bebfe6516d515b0db114','29805818346814e7f5cfb03ace0087528b6cb881a9e860a9e310dd53b124a429')
  gate=''' prior=D/'cmp25-00'
 outcome=json.loads(locked(prior/'run-b0/settled.json','63dfdceecb30d88ae5e4fd5d559e2f6550571db1aae47db0d471036deb4a9474'))
 post=json.loads(locked(prior/'post-after-abort.json','2d39620c15a3b376f25c0cd1b25b4fe757272e05091363bdbe52f1d8179e004c'))
 released=json.loads(locked(prior/'b0-first/release.json',outcome['files']['release.json']))
 evidence=json.loads(locked(prior/'length25.json','09ee2579e985c36cb709844510ce92b1abb87b63b52c2f5339baa222e85fb4d9'))
 assert outcome['rc']==released['rc']==1 and released['locks_closed'] and [z['ok']for z in released['first_idle']]==[True,True] and not evidence['known_unknown'] and post['hardware']['ports']==4 and post['hardware']['locks']==2
 assert plan['order']==['W16_EXT_03','W14_EXT_11','W17_EXT_07','W12_EXT_01']
'''
  s=s.replace(' return dict(plan=plan_h',gate+' return dict(plan=plan_h')
 ast.parse(s);derived(n,s.encode())
raw=sp.check_output([str(P.home()/'MedicalHarness/.venv/bin/python'),'-IBu','quality.py','plan']);plan=json.loads(raw);control=json.loads(original('plan.json'));diffs={k for k in set(control)|set(plan)if plan.get(k)!=control.get(k)};assert diffs=={'code','config','order','out','source','version','files'} and {k for k,v in control['files'].items()if plan['files'][k]!=v}=={'quality.py','run06.py'} and plan['code']==sci and plan['history'] is False
print('only changes',sorted(diffs));derived('plan.json',raw);names=sorted([*plan['files'],'plan.json','README.md','test06.py']);manifest=''.join(H((R/n).read_bytes())+'  '+n+'\n'for n in names).encode();derived('SHA256SUMS',manifest);print('plan',H(raw),'manifest',H(manifest),'config',plan['config'],'resolved',plan['resolved'])
