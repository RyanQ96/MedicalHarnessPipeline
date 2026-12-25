"""Only 00. New CMP25 B0 campaign. Check gates, record wall at final seal as well as teardown."""
import contextlib,hashlib,json,os,sys,subprocess,time,socket,stat,fcntl,shutil
from pathlib import Path as P
H=P.home();D=H/'MedHarnessCompute';A=D/'cmp25-retain2-00';R=D/'cmp25-retain2/bench25';OUT=A/'r2-first';LOG=A/'run-r2';py=H/'MedicalHarness/.venv/bin/python'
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
 locked(R/'README.md','16b39de841c71dcaf9135b20b531ba7415cfc39ba7389e6c8fb825f523145c82');locked(A/'input.json','78d1b37b8d848ba1cd1fb32f5ed64e46c93701b7384888e8721fb79d82e78e53');locked(A/'questions.jsonl','836a9dba0555c0048ff7283fa052a9a7577b92541594bc9f4c4ca8516d44e8af')
 material=locked(R/'plan.json',plan_h);plan=json.loads(material);assert plan['history'] is False and plan['out']==str(OUT)and plan['code']=='26f55b5fe7d6eaf9f50f656973a214695e7d8016' and plan['base']=='105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d'and plan['resolved']=='65344cba14cd285533f9ad0fb927024f5a3c291ade872a824d269aa943a7a715' and plan['config']=='91447d9c9b760c7fb97ba1135454e75e5df111f08d691a8d7b7eb6993f30c715' and [z['qid'] for z in plan['slots']]==['W12_EXT_11'];files=locked(R/'SHA256SUMS',files_h);seen=set()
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
 assert plan['order']==['W12_EXT_11']
 failed=D/'cmp25-r1-00'
 f1=json.loads(locked(failed/'run-r1/settled.json','f80de5d8ad28105d2c2b6f2173522c41b243de6743ae4ee494f735a38e0e7886'))
 off=json.loads(locked(failed/'r1-first/release.json',f1['files']['release.json']))
 stop=json.loads(locked(failed/'r1-first/failure.lock',f1['files']['failure.lock']))
 later=json.loads(locked(failed/'post-r1-after-abort.json','69b491a189490d2984a576446fbb12f8589a3e70ebb9b7a0c4d838d4e524e8de'))
 meta=json.loads(locked(failed/'r1-first-failure-meta.json','ea7dbd77a4057ddbe74e79436303d5b0f1bbd668b8e851717c43388a9d92b93c'))
 assert off['rc']==f1['rc']==1 and off['locks_closed'] and [z['ok']for z in off['first_idle']]==[True,True] and later['hardware']['locks']==2 and later['hardware']['ports']==4
 assert not stop['finished'] and meta['failed']==stop['partial'] and meta['known']==meta['attempts']==86 and not meta['unknown'] and not meta['claimable']
 prior_b=D/'cmp25-r2b-00';h=D/'cmp25-pair-structure-00';g=D/'cmp25-pair-G-00'
 report=json.loads(locked(prior_b/'R2B-final.json','abb8c77a042ecff21b6e3fb891ea4186d36b7cefc325e248a114d499944c6d16'));assert report['all_valid']==4 and report['internal_release'] and not report['usage']['unknown'] and report['slots']['3']['seal']=='d897cdc754a23e63d0df3b7179b41a265ce89a91f2a33d4e5f78216508a4b0b4'
 locked(prior_b/'post-r2-after-exit.json','3ba4052cf685172ba7d17553cf830e168764bb67b08e98e292a14f439ed86e34');locked(g/'post-G.json','b5d2d335ce7c99f8e883bd451591fa33c77f64c3d8c03ea6a444b89483841082')
 prior=json.loads(locked(h/'post-H.json','e87dace051681128cc59be6b64b34a221ce30ab8b1c4ba99348f83fa3099e46f'));term=json.loads(locked(h/'assigned/release.json',prior['release']));assert term['rc']==1 and term['first']==[True,True] and term['locks_closed'] and prior['hardware']['locks']==2 and prior['hardware']['ports']==4
 stop2=json.loads(locked(h/'assigned/failure.lock',term['files']['failure.lock']));assert stop2['reason']=='combined length' and stop2['attempts']==1 and stop2['active'] is None
 assert all(r['closed']for r in json.loads(locked(h/'assigned/closed.json',term['files']['closed.json'])))
 assert set(json.loads(locked(A/'unresolved.deny','bb7b5a0179bdeda08f4bfd815381dd12a1c0942e4bf09925230dab1e0d57408d')))==set(json.loads(locked(prior_b/'unresolved.deny','a1ff4e016cc97c1d4c7c3c32a5fd74b79f0ffb80cfe805e0788bb3f2cb921f84')))|{prior['denied']}
 assert os.environ['RETAIN2_OWNER_SHA']==sha(P(__file__).read_bytes()) and os.environ['RETAIN2_BENCH']==command('git','-C',str(R),'rev-parse','HEAD').decode().strip()
 return dict(plan=plan_h,manifest=files_h,runner=sha(P(__file__).read_bytes()),version=plan['code'],bench=command('git','-C',str(R),'rev-parse','HEAD').decode().strip(),at=time.time(),**hardware())

def run():
 mode,pin,manifest=sys.argv[1:];assert mode in ('verify','once-retain2');start=time.monotonic_ns();info=pre(pin,manifest);print('preflight',info,flush=True)
 if mode=='verify':return
 assert 1798204400<=time.time()<1798235000 and not os.path.lexists(OUT);LOG.mkdir(mode=0o700);t0=time.monotonic_ns();print('entry',save(LOG/'entry.json',dict(preflight=info,at=time.time(),cold_start_ns=start,launch_ns=t0)),flush=True)
 with (LOG/'public.txt').open('xb',buffering=0)as f:
  proc=subprocess.run([str(py),'-IBu',str(R/'quality.py'),'launch00',pin,manifest],stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.DEVNULL);os.fsync(f.fileno())
 now=time.monotonic_ns();out=(LOG/'public.txt').read_bytes();v=dict(rc=proc.returncode,external=(now-t0)/1e9,with_preflight=(now-start)/1e9,stdout_sha256=sha(out),at=time.time(),files={name:sha((OUT/name).read_bytes())for name in ('intake.lock','boot.json','results.lock','failure.lock','closed.json','first_idle.json','release.json','supervision_failed.json') if (OUT/name).is_file()});print('settled00',save(LOG/'settled.json',v),v,flush=True)
 for b in out.splitlines():
  if not b.startswith(b'{'):continue
  r=json.loads(b);print({k:r[k]for k in ('kind','qid','at','digest','elapsed','attempts','child_rc','first','error','times','export_clock_ns','valid_text')if k in r},flush=True)
 post=hardware();print('independent hardware',save(LOG/'hardware.json',post),post,flush=True);sys.exit(proc.returncode)
if __name__=='__main__':run()
