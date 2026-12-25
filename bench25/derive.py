"""Generate the gated CMP25 R2 measurement package deterministically from R1. Offline only."""
from pathlib import Path as P
import os,json,sys,hashlib,subprocess as sp,ast
R=P(__file__).resolve().parent;D=R.parent.parent;H=lambda b:hashlib.sha256(b).hexdigest();os.umask(0o077)
sci='105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d';prev='78b8fc5f783b520e14bb57b90065ab2a6a717dd0';bench='da0f0c2395c10a76ab1ad00db4af89042234eb66';assert R==P.cwd() and R==D/'cmp25-r2/bench25' and R==R.resolve() and sys.dont_write_bytecode and __debug__
def original(n):return sp.check_output(['git','--no-optional-locks','--no-replace-objects','show',bench+':bench25/'+n])
def derived(n,b):
 p=R/n;old=original(n);assert p.is_file()and p.resolve()==p and p.read_bytes()in (old,b),n
 if p.read_bytes()!=b:
  tmp=p.with_name(n+'.generated');tmp.open('xb').write(b);os.replace(tmp,p)
for n in ('billing.py','fixture25.py','scripts/__init__.py','scripts/full_writer_meter.py','run06.py'):assert (R/n).read_bytes()==original(n)
old=(D/'cmp25-r1-00/r1-first/config.toml').read_bytes();assert H(old)=='29805818346814e7f5cfb03ace0087528b6cb881a9e860a9e310dd53b124a429';cfg=H(old.replace(b'cmp25-memory-room',b'cmp25-binding-02'))
for n in ('quality.py','owner25.py','test06.py'):
 s=original(n).decode().replace('cmp25-r1','cmp25-r2').replace('r1-first','r2-first').replace('run-r1','run-r2').replace('cmp25-memory-room','cmp25-binding-02').replace(prev,sci).replace(H(original('README.md')),H((R/'README.md').read_bytes())).replace(H(old),cfg)
 if n=='quality.py':
  s=s.replace("['medharness/result_memory.py','tests/test_cmp25_headroom.py']", "['medharness/full_writer.py','medharness/result_memory.py','tests/test_cmp25_binding.py','tests/test_cmp25_headroom.py']");assert 'test_cmp25_binding' in s
 elif n=='owner25.py':
  s=s.replace('cmp25-cold-r1','cmp25-cold-r2').replace('1798180389<=time.time()<1798192800','1798183183<=time.time()<1798194600')
  gate=''' failed=D/'cmp25-r1-00'
 f1=json.loads(locked(failed/'run-r1/settled.json','f80de5d8ad28105d2c2b6f2173522c41b243de6743ae4ee494f735a38e0e7886'))
 off=json.loads(locked(failed/'r1-first/release.json',f1['files']['release.json']))
 stop=json.loads(locked(failed/'r1-first/failure.lock',f1['files']['failure.lock']))
 later=json.loads(locked(failed/'post-r1-after-abort.json','69b491a189490d2984a576446fbb12f8589a3e70ebb9b7a0c4d838d4e524e8de'))
 meta=json.loads(locked(failed/'r1-first-failure-meta.json','ea7dbd77a4057ddbe74e79436303d5b0f1bbd668b8e851717c43388a9d92b93c'))
 assert off['rc']==f1['rc']==1 and off['locks_closed'] and [z['ok']for z in off['first_idle']]==[True,True] and later['hardware']['locks']==2 and later['hardware']['ports']==4
 assert not stop['finished'] and meta['failed']==stop['partial'] and meta['known']==meta['attempts']==86 and not meta['unknown'] and not meta['claimable']
'''
  s=s.replace(' return dict(plan=plan_h',gate+' return dict(plan=plan_h')
 ast.parse(s);derived(n,s.encode())
raw=sp.check_output([str(P.home()/'MedicalHarness/.venv/bin/python'),'-IBu','quality.py','plan']);plan=json.loads(raw);control=json.loads(original('plan.json'));diffs={k for k in set(control)|set(plan)if plan.get(k)!=control.get(k)};assert diffs=={'code','config','out','source','version','files'} and {k for k,v in control['files'].items()if plan['files'][k]!=v}=={'quality.py'} and plan['code']==sci and plan['config']==cfg and plan['history'] is False
print('only changes',sorted(diffs));derived('plan.json',raw);names=sorted([*plan['files'],'plan.json','README.md','test06.py']);manifest=''.join(H((R/n).read_bytes())+'  '+n+'\n'for n in names).encode();derived('SHA256SUMS',manifest);print('plan',H(raw),'manifest',H(manifest),'config',plan['config'],'resolved',plan['resolved'])
