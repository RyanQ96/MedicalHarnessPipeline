"""Only 00. New CMP25 B0 campaign. Check gates, record wall at final seal as well as teardown."""
import contextlib,hashlib,json,os,sys,subprocess,time,socket,stat,fcntl,shutil
from pathlib import Path as P
H=P.home();D=H/'MedHarnessCompute';A=D/'qmap-carry-b-25-00';R=D/'qmap-carry-b-25/bench25';OUT=A/'r2-first';LOG=A/'run-r2';py=H/'MedicalHarness/.venv/bin/python'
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
 locked(R/'README.md','febf76fb130250fd85915b78bbbdd757d454b7e260015bf97118d94295e2445c');locked(A/'input.json','33cae27f5874c16e87fbcb05e257b52790451a9fb49f949b42159e0c95c3b5f6');locked(A/'questions.jsonl','af61450b0ec3db9b3dffd1b3606f3b6226f4299d49735229a901e0c6ff34b7a7')
 material=locked(R/'plan.json',plan_h);plan=json.loads(material);assert plan['history'] is False and plan['out']==str(OUT)and plan['code']=='5bbfd79ba1e84af8cb8817785c1648767dcd5258' and plan['base']=='105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d'and plan['resolved']=='98e665743ea6d453971c60cc24f062e60ed021211aa63d1dd238e200e5c87795' and plan['config']=='91c3627ec7053df8d0516930507e4245649b4b34cfee856db8b0c50f807a0a35' and [z['qid'] for z in plan['slots']]==['W17_EXT_02'];files=locked(R/'SHA256SUMS',files_h);seen=set()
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
 assert plan['order']==['W17_EXT_02']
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
 prior_a=D/'cmp25-r2-00';pr=D/'cmp25-retain2-00'
 baseline=json.loads(locked(prior_a/'R2A-final.json','c780d33b6ee726161bd65dee0da796d2e6b23c5037fa93093211e59cb00b63cc'))
 assert baseline['order']==['W16_EXT_03', 'W14_EXT_11', 'W17_EXT_07', 'W12_EXT_01'] and report['order'][1:2]==plan['order'] and baseline['internal_release'] and baseline['all_valid']==4 and not baseline['usage']['unknown'] and baseline['base']==plan['base']
 locked(prior_a/'post-r2-after-exit.json','1b407f2e1cf64ca4ec3665eaa5b2060d54ed741144db685628d5802c2ed3cd3c')
 failed_run=json.loads(locked(pr/'run-r2/settled.json','9f6ec10528653c693670e6d31eb9eeb8ee2bfc550e3a77ecb791ad80e4b28552'))
 release=json.loads(locked(pr/'r2-first/release.json',failed_run['files']['release.json']))
 post_pr=json.loads(locked(pr/'post-retain2.json','4273bd16865e88d12c5a4e7b6d815d955852c5abaf87472508a9722cdf2259b3'))
 assert failed_run['rc']==1 and 'supervision_failed.json' in failed_run['files'] and release['locks_closed'] and [x['ok']for x in release['first_idle']]==[True,False] and post_pr['admitted'] is False and post_pr['hardware']['ports']==4
 qa=D/'cmp25-qmap-a-00'
 settled=json.loads(locked(qa/'run-r2/settled.json','0a379c80faf99af230617d8f529f8682941f9442a1867625f39922a18ac98304'))
 rel=json.loads(locked(qa/'r2-first/release.json',settled['files']['release.json']))
 hw=json.loads(locked(qa/'post-qmap-a.json','5ba223b729563dabdda560cad1e90c65519b1135a1d5e773cf415e619f3a40db'))
 diag=json.loads(locked(qa/'diagnostic-qmap-a.json','d48d9db9884f5aee10c55259f2d56d563ba537579023c868b15241b90f646029'))
 assert not diag['admitted'] and not diag['score_permitted'] and hw['admitted'] is False and hw['hardware']['locks']==2 and hw['hardware']['ports']==4
 assert settled['rc']==1 and 'supervision_failed.json' in settled['files'] and rel['rc']==0 and rel['locks_closed'] and [x['ok']for x in rel['first_idle']]==[False,False]
 assert set(plan['order']).isdisjoint(baseline['order']) and report['base']==plan['base'] and report['all_valid']==4
 prev=D/'qmap-release-guard-v1-00'
 r=json.loads(locked(prev/'V1B-final.json','fca9617d1fd8cc687079af555bbc8926b517475c8365427e49d7ea1120f9b5d7'))
 x=json.loads(locked(prev/'run-r2/settled.json',r['settlement']));fw=json.loads(locked(prev/'r2-first/first_idle.json',x['files']['first_idle.json']));release=json.loads(locked(prev/'r2-first/release.json',x['files']['release.json']));end=json.loads(locked(prev/'post-B.json','b6ccd6cbfc004b98514b22a2d94272c0d4877f2b682c6a1525c211f1c8fe348a'))
 assert r['all_valid']==4 and r['base']=='6b97ebab8496dd09f46c5ca4651208ebfe624255' and r['internal_release'] and r['resolved']=='3132ca74bf066fe1dbc3f0564b7a7d0163bade2dcef2a9c3a56abc335e6a98eb' and r['order'][1:2]==plan['order'] and not r['usage']['unknown']
 assert x['rc']==release['rc']==fw['rc']==0 and fw['audit']['ok'] and release['locks_closed'] and release['first_idle']==fw['first'] and [z['ok']for z in fw['first']]==[True,True]
 assert end['settlement']==r['settlement']and end['hardware']['locks']==2 and end['hardware']['ports']==4
 for k,z in r['slots'].items():
  assert len(json.loads(locked(prev/('V1B'+k+'.counts.json'),z['counts_sha']))['rows'])==2 and not z['writer_fallback'] and not z['scope_fallback']
 last=D/'qmap-local-b-25-00';final=json.loads(locked(last/'L1B-final.json','591928254570652a847f97311901a7aa923b76d8fd2ac575d82d4f9af428d8e9'))
 assert final['all_valid']==4 and final['base']=='f29b209cd1f5ef7d295af68debf79fb094ed0044' and final['internal_release'] and final['resolved']=='3132ca74bf066fe1dbc3f0564b7a7d0163bade2dcef2a9c3a56abc335e6a98eb' and final['order'][1:2]==plan['order'] and not final['usage']['unknown']
 term=json.loads(locked(last/'run-r2/settled.json',final['settlement']));rel=json.loads(locked(last/'r2-first/release.json',term['files']['release.json']));first=json.loads(locked(last/'r2-first/first_idle.json',term['files']['first_idle.json']));hw=json.loads(locked(last/'post-B.json','f5c1b44e25cad64ea55fba0cffbfccbb4c342c90cb1b159de53fe8adf4095c11'))
 assert rel['rc']==first['rc']==term['rc']==0 and rel['locks_closed']and rel['first_idle']==first['first']and first['audit']['ok']and [v['ok']for v in first['first']]==[True,True]
 assert hw['settlement']==final['settlement']and hw['hardware']['ports']==4 and hw['hardware']['locks']==2 and all(len(x['reads'])==2 for x in final['slots'].values())
 source=D/'qmap-reg-b12-25-00';pair=json.loads(locked(source/'R3B-final.json','4cd1f5118a11243be86ffb2027cf79270c61d62b776a38e31a687e3e6009fedd'))
 assert pair['all_valid']==2 and pair['base']=='f0e5bee9fc9298adf82d788eff19d0575e6a951b' and pair['internal_release'] and pair['resolved']==final['resolved'] and pair['order'][1:2]==plan['order'] and not pair['usage']['unknown']
 term=json.loads(locked(source/'run-r2/settled.json',pair['settlement']));rel=json.loads(locked(source/'r2-first/release.json',term['files']['release.json']));first=json.loads(locked(source/'r2-first/first_idle.json',term['files']['first_idle.json']));hw=json.loads(locked(source/'post-B.json','9d8ea1cdb2f32a90d38286c45c27646d020a290dde52b45422077af896c055d9'))
 assert rel['rc']==first['rc']==term['rc']==0 and rel['locks_closed']and rel['first_idle']==first['first']and first['audit']['ok']and [v['ok']for v in first['first']]==[True,True]
 assert hw['settlement']==pair['settlement']and hw['hardware']['ports']==4 and hw['hardware']['locks']==2 and all(len(x['reads'])==2 for x in pair['slots'].values())
 offline=json.loads(locked(A/'audit-66d11a7c99.json','46076e608fe2bbc8232662901260c5c5ef79cbed8025d3d9c9b7b7b075190cb2'));assert [x['qid']for x in offline['V12'] if x['delta'] and x['baseline']!=x['proposed']]==plan['order']
 assert os.environ['CARRYMAP_OWNER_SHA']==sha(P(__file__).read_bytes()) and os.environ['CARRYMAP_BENCH']==command('git','-C',str(R),'rev-parse','HEAD').decode().strip()
 return dict(plan=plan_h,manifest=files_h,runner=sha(P(__file__).read_bytes()),version=plan['code'],bench=command('git','-C',str(R),'rev-parse','HEAD').decode().strip(),at=time.time(),**hardware())

def run():
 mode,pin,manifest=sys.argv[1:];assert mode in ('verify','once-carrymap');start=time.monotonic_ns();info=pre(pin,manifest);print('preflight',info,flush=True)
 if mode=='verify':return
 assert 1798246350<=time.time()<1798251200 and not os.path.lexists(OUT);LOG.mkdir(mode=0o700);t0=time.monotonic_ns();print('entry',save(LOG/'entry.json',dict(preflight=info,at=time.time(),cold_start_ns=start,launch_ns=t0)),flush=True)
 with (LOG/'public.txt').open('xb',buffering=0)as f:
  proc=subprocess.run([str(py),'-IBu',str(R/'quality.py'),'launch00',pin,manifest],stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.DEVNULL);os.fsync(f.fileno())
 now=time.monotonic_ns();out=(LOG/'public.txt').read_bytes();v=dict(rc=proc.returncode,external=(now-t0)/1e9,with_preflight=(now-start)/1e9,stdout_sha256=sha(out),at=time.time(),files={name:sha((OUT/name).read_bytes())for name in ('intake.lock','boot.json','results.lock','failure.lock','closed.json','first_idle.json','release.json','supervision_failed.json') if (OUT/name).is_file()});print('settled00',save(LOG/'settled.json',v),v,flush=True)
 for b in out.splitlines():
  if not b.startswith(b'{'):continue
  r=json.loads(b);print({k:r[k]for k in ('kind','qid','at','digest','elapsed','attempts','child_rc','first','error','times','export_clock_ns','valid_text')if k in r},flush=True)
 post=hardware();print('independent hardware',save(LOG/'hardware.json',post),post,flush=True);sys.exit(proc.returncode)
if __name__=='__main__':run()
