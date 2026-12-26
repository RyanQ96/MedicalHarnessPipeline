"""Offline preflight for the fresh pre-registered CMP25 B0. No service imports."""
import hashlib, json, os, socket, subprocess, sys, tomllib
from pathlib import Path as P

H=P('/home/qiurui96'); D=H/'MedHarnessCompute'; R=D/'qmap-carry-b-25/bench25'; W=D/'clinical-qmap-carry-25b'
A=D/'qmap-carry-b-25-00'; OUT=A/'r2-first'; S=D/'scope-devA-1223'; G=D/'a100_service_guard.py'
DEV=H/'MedicalHarnessReports/wt-preserve-writer-127b17f6/data/preserve/devA/assets.json'
BASE='105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d'; HEAD='5bbfd79ba1e84af8cb8817785c1648767dcd5258'
GUARD='fb6ccdd6c9212aef788d529e60382e7a286366cb78c6fd150f4b24936bbf4493'
ASSETS='0dd15405afe0e44e41acf34a9426445093a1b379b2f3ca34a3dbc009b6053868'
INPUT='33cae27f5874c16e87fbcb05e257b52790451a9fb49f949b42159e0c95c3b5f6'
QUESTIONS='af61450b0ec3db9b3dffd1b3606f3b6226f4299d49735229a901e0c6ff34b7a7'
CONTROL='bf408fb12b978bf163128a65ade5b3f5775977fd7dd8e05ebfbfa17945fc2ca3'
MANIFEST_IDS=('W14_EXT_01', 'W17_EXT_02', 'W12_EXT_11', 'W16_EXT_06')
IDS=MANIFEST_IDS[1:2]
OWNER='97478af1-fe0a-4419-ba38-8c635991fbe8'
PKG=('quality.py','billing.py','run06.py','scripts/__init__.py','scripts/full_writer_meter.py')

def check(ok, why):
    if not ok: raise RuntimeError(why)

def sha(b): return hashlib.sha256(b).hexdigest()
def wire(v): return json.dumps(v,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(',',':')).encode()
def read(p,digest=None):
    check(p.resolve()==p and p.is_file(),'path '+p.name)
    b=p.read_bytes();check(not digest or sha(b)==digest,'digest '+p.name);return b

def git(*args):
    return subprocess.check_output(['/usr/bin/git','--no-optional-locks','--no-replace-objects','-C',str(W),*args],
        env=dict(PATH='/usr/bin:/bin',GIT_NO_LAZY_FETCH='1',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null'),timeout=30)

def sources():
    check(W==W.resolve() and git('rev-parse','HEAD').decode().strip()==HEAD,'scientific HEAD')
    check(not git('status','--porcelain','-uall'),'dirty source')
    check(git('diff','--name-only',BASE,HEAD).decode().splitlines()==['clinical_qmap_v1.md', 'clinical_qmap_v11.md', 'clinical_qmap_v12.md', 'clinical_qmap_v13.md', 'medharness/full_writer.py', 'medharness/registration_carry.py', 'medharness/scope_synthesis.py', 'medharness/study_binding.py', 'tests/test_clinical_qmap.py', 'tests/test_qmap_registry.py', 'tests/test_qmap_result_carry.py'],'delta');read(W/'medharness/result_memory.py','ad7ed8b9c9e55f70142513610b5e8ab5c55de6f612098c0ea27e60d950397b09')
    read(R/'README.md','febf76fb130250fd85915b78bbbdd757d454b7e260015bf97118d94295e2445c')
    read(A/'unresolved.deny','bb7b5a0179bdeda08f4bfd815381dd12a1c0942e4bf09925230dab1e0d57408d')
    pins={}
    for directory in ('medharness','configs'):
        listing=git('ls-tree',HEAD+':'+directory).decode().splitlines()
        tree={line.split('\t')[1]:line.split()[2] for line in listing if line.startswith('100644 blob ')}
        if directory=='medharness':
            names=set(tree);check({p.name for p in (W/directory).iterdir() if p.name!='__pycache__'}==names,'python inventory')
        else:
            names=set();name='w15_recheck.toml'
            while name:
                check(name in tree and name not in names,'extends');names.add(name)
                name=tomllib.loads(git('cat-file','blob',tree[name]).decode()).get('extends')
        for name in names:
            path=directory+'/'+name; b=read(W/path)
            check(hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==tree[name],'source '+name)
            pins[path]=sha(b)
    m=read(R/'scripts/full_writer_meter.py','2b229fb9e6e8f95ee32397ab0cc86c3568597f7230cb27a7c514e1df5e77317b')
    check(m==git('cat-file','blob',HEAD+':scripts/full_writer_meter.py'),'original meter')
    read(G,GUARD);return sha(wire(pins))

def inputs():
    m=json.loads(read(A/'input.json',INPUT));qs=read(A/'questions.jsonl',QUESTIONS).splitlines(keepends=True)
    check(m['ids']==list(MANIFEST_IDS)==list(m['lines']) and m['questions']==QUESTIONS and m['assets']==ASSETS,'manifest')
    rows=dict(zip(MANIFEST_IDS,qs,strict=True))
    for q,b in rows.items():
        check(b.endswith(b'\n') and sha(b)==m['lines'][q],'question line')
        row=json.loads(b);check(set(row)=={'info_need_id','info_need'} and row['info_need_id']==q and type(row['info_need']) is str and row['info_need'].strip(),'scope')
    return {qid:rows[qid] for qid in IDS}

def config():
    # Sole historical object allowed: a config, never resolve its original extends.
    old=D/'night-devB-1223'; b=read(old/'data/frozen-B-01/config.toml',CONTROL)
    check(b.count(bytes(old))==1 and b.endswith(b'\n'),'control config')
    check(b.count(b'timeout = 300')==2 and b'seed' not in b,'original timeout and defaults')
    return b.replace(bytes(old),bytes(W)).replace(b'timeout = 300',b'timeout = 900\nseed = 25')+b'carry_registration = true\n\n[study_binding]\nquestion_conditioned = true\n'

def science():
    check(not any(x in sys.modules for x in ('torch','medharness','scripts','a100_service_guard')),'preload')
    sys.pycache_prefix=str(R/'no-bytecode');check(not os.path.lexists(sys.pycache_prefix),'bytecode')
    sys.path[:0]=[str(R),str(W)]
    from scripts import full_writer_meter as meter
    from medharness import cli,full_writer,scope_synthesis,export,pipeline,comparison_completion
    check(P(meter.__file__)==R/'scripts/full_writer_meter.py' and all(P(m.__file__).parent==W/'medharness' for m in (cli,full_writer,scope_synthesis,export,pipeline,comparison_completion)) and 'torch' not in sys.modules,'source origin')
    return cli

def expected(cli,b):
    cfg=cli.load_config(W/'configs/w15_recheck.toml')
    check(cfg['reconsider']==dict(mode='check',confirm=True) and 'full_writer' not in cfg,'recheck')
    cfg['scope_synthesis'].update(complementary=True,guard_challenged_fills=True)
    cfg['full_writer']=dict(enabled=True,order='uses_first',revision='preserve_explicit',outcome_map='off',relation_completion=True)
    cfg['name']='A100-24554-fresh-S021-P1';cfg['run']['workers']=1
    for k,p in [('llm',32571),('verifier',32572)]:cfg[k].update(base_url=f'http://127.0.0.1:{p}',timeout=900,seed=25)
    check(sha(wire(cfg))=='853149d8c5e68e29f316b05dc311536fe198675a33e3bb46b1cfe373a88e0e2f' and cfg['report_reader']==dict(workers=3,relevance=True),'baseline mismatch')
    cfg['study_binding']['question_conditioned']=True
    check(sha(wire(cfg))=='3132ca74bf066fe1dbc3f0564b7a7d0163bade2dcef2a9c3a56abc335e6a98eb','v12 mismatch')
    cfg['full_writer']['carry_registration']=True
    # Independently expand the historical template against the pinned inherited chain.
    overlay=tomllib.loads(b.decode());check(overlay.pop('extends')==str(W/'configs/w15_recheck.toml'),'config root')
    base=cli.load_config(W/'configs/w15_recheck.toml')
    for k,v in overlay.items():base[k]={**base[k],**v} if isinstance(v,dict) and k in base else v
    check(wire(cfg)==wire(base),'deploy config');return cfg

def preflight():
    check(sys.flags.isolated and not sys.flags.optimize and sys.flags.dont_write_bytecode and P(__file__).resolve()==R/'quality.py' and P.cwd()==R==R.resolve() and socket.gethostname()=='devvm24554.rva0.facebook.com','wrong environment')
    check(all(os.getenv(k)=='1' for k in ('HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE','HF_HUB_DISABLE_TELEMETRY','GIT_NO_LAZY_FETCH')) and os.environ.get('CUDA_VISIBLE_DEVICES')=='','not offline')
    src=sources();rows=inputs();b=config();cli=science();cfg=expected(cli,b)
    plan=dict(version='clinical/qmap-carry-b-25-v1',code=HEAD,base=BASE,source=src,files={n:sha(read(R/n)) for n in PKG},input=INPUT,questions=QUESTIONS,
              order=IDS,slots=[dict(qid=q,line=sha(rows[q])) for q in IDS],assets=ASSETS,guard=GUARD,control=CONTROL,config=sha(b),resolved=sha(wire(cfg)),
              cwd=str(S),out=str(OUT),bounds=dict(upstream=200,terminal=4,serial=True,seconds=23100,app_fraction=.13),history=False)
    return plan,rows,b,cfg

def main():
    os.umask(0o077);plan,rows,b,cfg=preflight();raw=wire(plan)+b'\n'
    if sys.argv[1:]==['plan']:
        sys.stdout.buffer.write(raw);return
    check(len(sys.argv)==4 and sys.argv[1]=='launch00' and os.getenv('AGENTCLOUD_SESSION_ID')==OWNER,'owner only')
    check(read(R/'plan.json',sys.argv[2])==raw,'plan lock');manifest=read(R/'SHA256SUMS',sys.argv[3]);seen=set()
    for line in manifest.decode().splitlines():
        digest,n=line.split('  ');check(n not in seen and n in (*PKG,'README.md','test06.py','plan.json'),'inventory');read(R/n,digest);seen.add(n)
    check(seen==set((*PKG,'README.md','test06.py','plan.json')),'incomplete seal')
    check(P(sys.executable)==H/'MedicalHarness/.venv/bin/python' and not os.path.lexists(OUT),'interpreter or occupied')
    from run06 import launch
    launch(plan,rows,b,cfg,sha(raw),sha(manifest))

if __name__=='__main__':
    sys.modules['quality']=sys.modules[__name__]
    try:main()
    except BaseException as exc:
        print('REFUSED',type(exc).__name__,file=sys.stderr,flush=True);sys.exit(1)
