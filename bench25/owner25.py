"""Only 00. New CMP25 B0 campaign. Check gates, record wall at final seal as well as teardown."""
import contextlib,hashlib,json,os,sys,subprocess,time,socket,stat,fcntl,shutil
from pathlib import Path as P
H=P.home();D=H/'MedHarnessCompute';A=D/'cmp25-r2-00';R=D/'cmp25-r2/bench25';OUT=A/'r2-first';LOG=A/'run-r2';py=H/'MedicalHarness/.venv/bin/python'
os.umask(0o077);sha=lambda b:hashlib.sha256(b).hexdigest();ID='97478af1-fe0a-4419-ba38-8c635991fbe8'
def save(p,v):
 b=(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
 with p.open('xb')as f:f.write(b);f.flush();os.fsync(f.fileno())
 return sha(b)
def locked(p,h):
 b=p.read_bytes();assert p.resolve()==p and p.is_file()and sha(b)==h,p;return b
def command(*args):return subprocess.check_output(args,timeout=90)
def sig(p,v):
 s=p.lstat();assert p==p.resolve()and stat.S_ISREG(s.st_mode)and[s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns]==v,p.name

def hardware():
 pins=json.loads(locked(A/'scope-assets00.json','5149201392acc8ea196b86b71e8c5eb502b76b5677b50ed0e202c3db0afff87c'));assert len(pins)==161
 for k,(digest,v)in pins.items():sig(D/'scope-devA-1223/data'/k,v)
 w=json.loads(locked(D/'devA-001-weights.json','5a41de9dbfc6425b1280f3d3b52e963ec9d38488a36bae95dfd66aefd16ba271'));assert len(w)==38
 for k,v in w.items():sig(P(k),v)
 assert not command('nvidia-smi','--query-compute-apps=pid','--format=csv,noheader,nounits').strip();cards=command('nvidia-smi','--query-gpu=index,memory.used,utilization.gpu,compute_cap','--format=csv,noheader,nounits').decode().strip().splitlines();assert len(cards)==2
 with contextlib.ExitStack()as st:
  for i,z in enumerate(cards):
   k,m,u,c=map(str.strip,z.split(','));assert int(k)==i and int(m)<128 and int(u)<2 and c=='8.0';p=D/f'gpu{i}.flock';f=st.enter_context(os.fdopen(os.open(p,os.O_RDWR|os.O_NOFOLLOW),'r+'));s=os.fstat(f.fileno());assert s.st_nlink==1 and s.st_uid==os.getuid()and stat.S_ISREG(s.st_mode)and os.path.samestat(s,p.lstat());fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  for port in (32571,32572,32671,32672):st.enter_context(socket.socket()).bind(('127.0.0.1',port))
 return dict(assets=len(pins),weights=len(w),cards=cards,locks=2,ports=4)

def pre(plan_h,files_h):
 assert sys.flags.isolated and not sys.flags.optimize and sys.dont_write_bytecode and P.cwd()==R==R.resolve() and P(sys.executable)==py and __debug__ and os.environ['AGENTCLOUD_SESSION_ID']==ID and socket.gethostname()=='devvm24554.rva0.facebook.com'
 assert os.environ['CUDA_VISIBLE_DEVICES']=='' and os.environ['GIT_OPTIONAL_LOCKS']=='0' and all(os.environ[k]=='1'for k in ('HF_HUB_OFFLINE','HF_HUB_DISABLE_TELEMETRY','TRANSFORMERS_OFFLINE','GIT_NO_LAZY_FETCH'));assert not os.path.lexists(OUT)and not os.path.lexists(LOG) and A.resolve()==A and shutil.disk_usage(A).free>(100<<30)
 locked(R/'README.md','322e93be45463b5b04c1784663c8bcef20cc068a4551960702b41762147cc8d6');locked(A/'input.json','1e90e31ee8ad1d94c9cf6474fc6dd6a078eef5ca9d2410b14abdea851edb98f3');locked(A/'questions.jsonl','ba2ac64c767f4bd1c240d27871c392bc32cbfa1c4de9ca35acd5d4cd4b9c5b6b')
 material=locked(R/'plan.json',plan_h);plan=json.loads(material);assert plan['history'] is False and plan['out']==str(OUT)and plan['code']=='105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d' and plan['base']=='6b5c4c1033c2378a0538d5bef91f7c047e24b73f'and plan['resolved']=='853149d8c5e68e29f316b05dc311536fe198675a33e3bb46b1cfe373a88e0e2f' and plan['config']=='367754c25090a1a66bb40cd5563214554d83af4d2fb5340b7a28529c79d29a3b' and [z['qid'] for z in plan['slots']]==['W12_EXT_01','W16_EXT_03','W14_EXT_11','W17_EXT_07'];files=locked(R/'SHA256SUMS',files_h);seen=set()
 for line in files.decode().splitlines():
  h,f=line.split('  ');assert f not in seen and not P(f).is_absolute()and '..'not in P(f).parts;locked(R/f,h);seen.add(f)
 assert set(plan['files'])<=seen and 'plan.json'in seen
 assert command(str(py),'-IBu',str(R/'quality.py'),'plan')==material
 assert not command('git','-C',str(R),'status','--porcelain','-uall')
 prior=D/'cmp25-00'
 outcome=json.loads(locked(prior/'run-b0/settled.json','63dfdceecb30d88ae5e4fd5d559e2f6550571db1aae47db0d471036deb4a9474'))
 post=json.loads(locked(prior/'post-after-abort.json','2d39620c15a3b376f25c0cd1b25b4fe757272e05091363bdbe52f1d8179e004c'))
 released=json.loads(locked(prior/'b0-first/release.json',outcome['files']['release.json']))
 evidence=json.loads(locked(prior/'length25.json','09ee2579e985c36cb709844510ce92b1abb87b63b52c2f5339baa222e85fb4d9'))
 assert outcome['rc']==released['rc']==1 and released['locks_closed'] and [z['ok']for z in released['first_idle']]==[True,True] and not evidence['known_unknown'] and post['hardware']['ports']==4 and post['hardware']['locks']==2
 assert plan['order']==['W16_EXT_03','W14_EXT_11','W17_EXT_07','W12_EXT_01']
 failed=D/'cmp25-r1-00'
 f1=json.loads(locked(failed/'run-r1/settled.json','f80de5d8ad28105d2c2b6f2173522c41b243de6743ae4ee494f735a38e0e7886'))
 off=json.loads(locked(failed/'r1-first/release.json',f1['files']['release.json']))
 stop=json.loads(locked(failed/'r1-first/failure.lock',f1['files']['failure.lock']))
 later=json.loads(locked(failed/'post-r1-after-abort.json','69b491a189490d2984a576446fbb12f8589a3e70ebb9b7a0c4d838d4e524e8de'))
 meta=json.loads(locked(failed/'r1-first-failure-meta.json','ea7dbd77a4057ddbe74e79436303d5b0f1bbd668b8e851717c43388a9d92b93c'))
 assert off['rc']==f1['rc']==1 and off['locks_closed'] and [z['ok']for z in off['first_idle']]==[True,True] and later['hardware']['locks']==2 and later['hardware']['ports']==4
 assert not stop['finished'] and meta['failed']==stop['partial'] and meta['known']==meta['attempts']==86 and not meta['unknown'] and not meta['claimable']
 return dict(plan=plan_h,manifest=files_h,runner=sha(P(__file__).read_bytes()),version=plan['code'],bench=command('git','-C',str(R),'rev-parse','HEAD').decode().strip(),at=time.time(),**hardware())

def run():
 mode,pin,manifest=sys.argv[1:];assert mode in ('verify','cmp25-cold-r2');start=time.monotonic_ns();info=pre(pin,manifest);print('preflight',info,flush=True)
 if mode=='verify':return
 assert 1798183183<=time.time()<1798194600 and not os.path.lexists(OUT);LOG.mkdir(mode=0o700);t0=time.monotonic_ns();print('entry',save(LOG/'entry.json',dict(preflight=info,at=time.time(),cold_start_ns=start,launch_ns=t0)),flush=True)
 with (LOG/'public.txt').open('xb',buffering=0)as f:
  proc=subprocess.run([str(py),'-IBu',str(R/'quality.py'),'launch00',pin,manifest],stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.DEVNULL);os.fsync(f.fileno())
 now=time.monotonic_ns();out=(LOG/'public.txt').read_bytes();v=dict(rc=proc.returncode,external=(now-t0)/1e9,with_preflight=(now-start)/1e9,stdout_sha256=sha(out),at=time.time(),files={name:sha((OUT/name).read_bytes())for name in ('intake.lock','boot.json','results.lock','failure.lock','closed.json','first_idle.json','release.json','supervision_failed.json') if (OUT/name).is_file()});print('settled00',save(LOG/'settled.json',v),v,flush=True)
 for b in out.splitlines():
  if not b.startswith(b'{'):continue
  r=json.loads(b);print({k:r[k]for k in ('kind','qid','at','digest','elapsed','attempts','child_rc','first','error','times','export_clock_ns','valid_text')if k in r},flush=True)
 post=hardware();print('independent hardware',save(LOG/'hardware.json',post),post,flush=True);sys.exit(proc.returncode)
if __name__=='__main__':run()
