"""CMP25-G: pure intake/preflight of already accepted public releases, never the downstream reader materials. No dispatch."""
import hashlib,sys,json,os,tomllib,subprocess as sp
from pathlib import Path as P
Q=P(__file__).resolve().parent;D=Q.parent;R=D/'clinical-pair-structure-25';I=Q;A=D/'cmp25-r2-00';B=D/'cmp25-r2b-00';H=lambda b:hashlib.sha256(b).hexdigest();os.umask(0o077)
assert __debug__ and sys.flags.isolated and sys.dont_write_bytecode and P.cwd()==Q and Q==P.home()/'MedHarnessCompute/cmp25-pair-structure-00'
BASE='105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d';CODE='a3c164ee1fee8d7af7ced112ce45df6970367da7';CFG='853149d8c5e68e29f316b05dc311536fe198675a33e3bb46b1cfe373a88e0e2f';slots=[('A1','W12_EXT_01','2391b340369babf759d23b965cac8da461f68445f63d85e00cad73ee3524541f'),('A2','W16_EXT_03','1b3a5c45e7d2bcc07c5ba3fb7cd84ae64f6cbca82054cd340c104d01cf0ad137'),('A3','W14_EXT_11','650f0431c0c34ba82e3e230c968961d3f387cffad893f498ad56ece321bcd9a1'),('A4','W17_EXT_07','8a89595a9c7f0feaf4c18f4a4d474c168e538ad858edd3bbedae31ef93d0abc0'),('B1','W14_EXT_01','af9948306fe5dc36c2a324eb38975c55dc2022b43038adac1fea906cdcdbf23b'),('B2','W17_EXT_02','caade7060caf3a3087bd52c0510681702e63c59719c12770c4d9303e01f3e8ce'),('B3','W12_EXT_11','d897cdc754a23e63d0df3b7179b41a265ce89a91f2a33d4e5f78216508a4b0b4')]

def read(p,h):
 assert p.resolve()==p and p.is_file();b=p.read_bytes();assert H(b)==h,p;return b
def obj(pairs):
 d=dict(pairs);assert len(pairs)==len(d);return d
def bad(x):raise ValueError('nonfinite')
def J(b):return json.loads(b,object_pairs_hook=obj,parse_constant=bad)
def git(*args):return sp.check_output(['/usr/bin/git','--no-optional-locks','--no-replace-objects','-C',str(R),*args],env=dict(GIT_ALLOW_PROTOCOL='',GIT_NO_LAZY_FETCH='1',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null',PATH='/usr/bin:/bin'),timeout=30)
def roots():
 read(Q/'DESIGN.md','8438255d646cc347f1d71ff15c3e7e469e55ab688be1ea0e88d3f2a6ac21eacd');read(I/'paired.py','8459f1ec9c8c0ef1937230bf5b2a564e410f82fb04784fc637e0a681fc9f5536');assert git('rev-parse','HEAD').decode().strip()==CODE and not git('status','--porcelain','-uall');assert git('diff','--name-only',BASE,CODE).decode().splitlines()==['CLINICAL_PAIR_GUIDE.md','CLINICAL_PAIR_STRUCTURE.md','medharness/full_writer.py','medharness/pair_guide.py','medharness/pair_structure.py','tests/clinical_pair_guide_cpu.py','tests/clinical_pair_structure_cpu.py'];assert H(git('show',BASE+':medharness/full_writer.py'))=='110598b28fcbe069f5a3ad1c0f6c5137b28f136d00d934f7309aaafa44b2213d'
 for d in ['medharness','configs']:
  files={s.split('\t')[1]:s.split()[2]for s in git('ls-tree',CODE+':'+d).decode().splitlines() if s.startswith('100644 blob ')}
  if d=='medharness':assert set(files)=={f.name for f in (R/d).iterdir()if f.name!='__pycache__'}
  for name,h in files.items():
   p=R/d/name;assert p.resolve()==p;b=p.read_bytes();assert hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==h
 read(R/'medharness/pair_guide.py','b5966ec2cabce1337049b9539d194583ac01293e52dd9225d94b06400c8bea21');read(R/'medharness/full_writer.py','8cd73c6460e33ccc9a2153f2b83bf4d1ced21f3dfd5a3698381e8c9db2155f09')
 read(R/'medharness/pair_structure.py','722599c472aba44a90cde0bd51ede1fd2ea176f5bfee9c71e7fb46fff3879764')
def setup():
 global paired,pg,api
 sys.pycache_prefix=str(Q/'no-bytecode');assert not P(sys.pycache_prefix).exists();sys.path[:0]=[str(I),str(R)]
 import paired,jsonschema
 from medharness import pair_structure as pg,pipeline,full_writer,export,_writer_contract,comparison_completion,relation_completion
 assert all(P(y.__file__).parent==R/'medharness'for x,y in sys.modules.items()if x.startswith('medharness.')and getattr(y,'__file__',None)) and P(paired.__file__)==I/'paired.py';api=paired._package('pair_structure',pg)
def config(base):
 first=tomllib.loads(read(base/'r2-first/config.toml','367754c25090a1a66bb40cd5563214554d83af4d2fb5340b7a28529c79d29a3b').decode());assert first.pop('extends')==str(D/'cmp25-binding-02/configs/w15_recheck.toml');configs=[first];n='w15_recheck.toml'
 while n:
  assert n==P(n).name and len(configs)<50;row=tomllib.loads((R/'configs'/n).read_text());n=row.pop('extends',None);configs.append(row)
 c={}
 for x in reversed(configs):
  for k,v in x.items():c[k]={**c[k],**v}if k in c and isinstance(v,dict)else v
 assert paired.digest(c)==CFG;return c

def project(t):
 e=t['events'];w=e[-1];assert w['stage']=='full_writer';ix,=[i for i,k in enumerate(e)if k['stage']=='full_writer_write'];assert [x['stage'] for x in e[ix:-1]]==['full_writer_'+k for k in paired.STEPS];s={k:t[k]for k in ('qid','question','plan','docs','rounds','spans','done')};s.update(original=w['original'],prior_evidence=w['prior_evidence'],events=[])
 for old in e[:ix]:
  stage=old['stage'];keys={'stage','error'}|set(paired._DETAILS.get(stage,'').split());z={k:v for k,v in old.items()if k in keys}
  if stage in paired._RESPONSES:z['response']={k:v for k,v in old.get('response',{}).items()if k in paired._RESPONSES[stage].split()}
  s['events'].append(z)
 paired._projection(s);return s,e[ix]['request_sha256']

def inspect(code,qid,pin):
 base=A if code[0]=='A' else B;f=base/'r2-first'/qid/'public';z=J(read(f/'settled.lock',pin));assert z['git']==BASE and z['qid']==qid and z['plan']==('7ec044a530704a9a4fced74990ade9a9da7e52a684682a42d05ac610b5c34896' if base==A else 'e1bf2e84f3c9f22d41d0d82000759204a7b24b00187011e8aae4bed5260872d9') and not z['usage']['unknown'];b=J(read(f/'bill.json',z['bill']));assert b['usage']==z['usage']and not b['first'] and b['calls']['W1']['step']=='write';s,old=project(J(read(f/'trace.json',z['trace'])));assert old==b['calls']['W1']['request']and s['qid']==qid;cfg=config(base);rel=paired.Release(qid,BASE,paired.digest(s),paired.digest(s['events']),CFG,old);state=paired._state(api,s);paired._sources(api,state);assert paired.digest(dict(s,events=state.events))==rel.pre_state_sha256;control,proposal,sch,targets=paired._w1(api,state,cfg['full_writer'],'pair_structure');d=pg.reconstruct(state);assert H(control)==old==d['original_w1_sha256'] and H(proposal)==d['structured_w1_sha256'] and (control!=proposal)==d['eligible'];assert len(proposal)<=30720 and len(proposal)-len(control)<=3072 and H(proposal)not in J(read(base/'unresolved.deny','a1ff4e016cc97c1d4c7c3c32a5fd74b79f0ffb80cfe805e0788bb3f2cb921f84'))
 return rel,s,cfg,dict(slot=code,source=pin,control=old,guided=H(proposal),input=rel.pre_state_sha256,events=rel.dependency_sha256,delta=len(proposal)-len(control),pair=d['pair'])

def offline(e,a):
 if e.startswith(('socket.','subprocess.','os.system','os.fork','os.exec'))or e=='import' and a[0].split('.')[0]in ('torch','transformers','sglang')or e=='open'and str(a[0]).startswith(('/dev/nvidia','/dev/kfd')):raise PermissionError(e)
if __name__=='__main__':
 roots();sys.addaudithook(offline);setup();assert len(sys.argv)<=2
 if len(sys.argv)==2:slots.append(('B4','W16_EXT_06',sys.argv[1]))
 for slot in slots:
  rel,s,cfg,row=inspect(*slot);print(json.dumps(row,sort_keys=True))
