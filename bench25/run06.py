"""Real execution is only through quality.main and only for 00. Never import guard offline."""
import concurrent.futures as cf
import contextlib, gc, hashlib, json, os, signal, sys, threading, time, types
import quality as q
from quality import P,R,W,S,G,OUT,IDS,check,sha,read,wire
from billing import Bill,cli,put,seal,sync,obj


def verify_assets():
    pins=json.loads(read(q.DEV,q.ASSETS))['resources']
    for source in ('pubmed','pmc'):
        for f in ('build','meta'):read(S/'data/index'/source/(f+'.json'),pins[source][f])
    for m in ('medcpt','medcpt-query','dense-pmc'):
        dense=m=='dense-pmc';root=S/'data'/('w2' if dense else 'models')/m
        prov=root/('build.json' if dense else 'provenance.json')
        hashes=json.loads(read(prov,pins['dense'] if dense else pins[m]['provenance']))['sha256']
        for name in (['pmids.txt','vectors.f16'] if dense else list(hashes)):
            p=root/name;check(p==p.resolve() and p.is_relative_to(root),'asset path')
            with p.open('rb') as f:check(hashlib.file_digest(f,'sha256').hexdigest()==hashes[name],'asset')


def no_remote(event,args):
    if event=='socket.connect' and isinstance(args[1],tuple):
        check(args[1][:2] in [('127.0.0.1',32571),('127.0.0.1',32572)],'local only')


def verify_env(plan,guard,rows,b,cfg):
    guard.checkweights();check(q.sources()==plan['source'] and q.inputs()==rows,'source or questions changed')
    for name,h in plan['files'].items():read(R/name,h)
    check(P.cwd()==S==S.resolve() and q.config()==b==read(OUT/'config.toml') and cli.load_config(OUT/'config.toml')==cfg,'config drift')
    check(all(P(m.__file__).parent==W/'medharness' for k,m in tuple(sys.modules.items()) if k=='medharness' or k.startswith('medharness.')),'mixed imports')


def progress(kind,**kw):print(wire(dict(kind=kind,**kw)).decode(),flush=True)

def launch_services(servers,pool):
    jobs=[pool.submit(s.start) for s in servers];cf.wait(jobs)
    return [{k:v for k,v in j.result().items() if k in ('role','model','gpu','pid','seconds')} for j in jobs]

def terminate(servers,pool):
    jobs=[pool.submit(s.close) for s in servers];cf.wait(jobs);records=[]
    for s,j in zip(servers,jobs):
        try:
            record=j.result();check(s.p is None or s.p.poll() is not None,'not exited');records.append(dict(role=s.tag,closed=True,detail=record))
        except BaseException as e:records.append(dict(role=s.tag,closed=False,error=type(e).__name__))
    seal(OUT/'closed.json',dict(services=records,at=time.time()));check(all(r['closed'] for r in records),'failed close')


def supervise(guard,servers,plan,rows,b,cfg,pin,start,parent):
    done={};fatal=threading.Event();current=None
    def gate():
        try:
            check(not fatal.is_set() and os.getppid()==parent and time.monotonic()-start<23100,'stopped or expired')
            guard.checkweights()
            for s in servers:s.validate()
        except BaseException:fatal.set();raise
    def stop(sig,frame):fatal.set()
    for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):signal.signal(sig,stop)
    try:
        with cf.ThreadPoolExecutor(2) as pool:
            try:
                # The frozen guard may print a raw startup tail on failure; never forward it.
                with open(os.devnull,'w') as sink,contextlib.redirect_stdout(sink),contextlib.redirect_stderr(sink):
                    ready=launch_services(servers,pool)
                seal(OUT/'boot.json',dict(services=ready,at=time.time()));progress('ready',times=[r['seconds'] for r in ready])
                gate();os.environ['CUDA_VISIBLE_DEVICES']=servers[1].uid;servers[1].app=os.getpid()
                import torch
                check(torch.cuda.device_count()==1 and torch.cuda.get_device_capability()==(8,0),'app device')
                torch.cuda.set_per_process_memory_fraction(.13,0);sys.addaudithook(no_remote)
                check(tuple(plan['order'])==IDS[1:]+IDS[:1],'fixed order')
                for qid in plan['order']:
                    gate();verify_env(plan,guard,rows,b,cfg);folder=OUT/qid;folder.mkdir(mode=0o700);sync(OUT)
                    path=folder/'question.jsonl';put(path,rows[qid]);text=json.loads(rows[qid])['info_need']
                    check(cli.load_questions(path)==[(qid,text)] and qid not in done,'fresh input')
                    current=Bill(folder,qid,cfg,gate);progress('begin',qid=qid,at=time.time())
                    with open(os.devnull,'w') as sink,contextlib.redirect_stdout(sink),contextlib.redirect_stderr(sink),current.install():
                        cli.main(['run','--config',str(OUT/'config.toml'),'--questions',str(path),'--out',str(folder/'run')])
                    gate();verify_env(plan,guard,rows,b,cfg);check(rows[qid]==read(path),'question drift')
                    digest,summary=current.publish(text,pin);done[qid]=digest;current=None
                    progress('settled',qid=qid,digest=digest,elapsed=summary['elapsed'],attempts=summary['usage']['attempts'],export_clock_ns=time.monotonic_ns(),at=time.time(),valid_text=bool(summary['sentences'] and summary['refs']))
                    gc.collect();torch.cuda.empty_cache()
                gate();check(tuple(done)==tuple(plan['order']),'incomplete')
                seal(OUT/'results.lock',dict(pins=done,plan=pin,seconds=round(time.monotonic()-start,3)))
            except BaseException as e:
                fatal.set()
                if current:current.stop('question',e)
                failure=dict(error=type(e).__name__,at=time.time(),finished=done,first=current.first if current else None)
                try:
                    if current:failure['partial']=seal(current.root/'partial.json',current.count())
                except BaseException as secondary:failure['partial_error']=type(secondary).__name__
                seal(OUT/'failure.lock',failure);raise
            finally:
                fatal.set();terminate(servers,pool)
        return 0
    except BaseException as e:
        progress('stopped',error=type(e).__name__,settled=list(done));return 1


def post(guard,servers):
    records=[]
    for s in servers:
        row=dict(gpu=s.i,ok=False,at=time.time())
        try:
            s.guard_lock();check(guard.idle(s.i)==s.uid,'identity');row['ok']=True
        except BaseException as e:row['error']=type(e).__name__
        records.append(row)
    return records


def hold(guard,servers,plan,rows,b,cfg,pin,manifest,start):
    # fork before any pool/CUDA initialization. Child inherits both existing flock OFDs;
    # no close/reopen or explicit LOCK_UN on either side. Parent never imports torch.
    with contextlib.ExitStack() as stack:
        for s in servers:s.lock(stack)
        check(servers[0].uid!=servers[1].uid and threading.active_count()==1 and 'torch' not in sys.modules,'fork state')
        verify_env(plan,guard,rows,b,cfg)
        seal(OUT/'intake.lock',dict(plan=plan,pin=pin,manifest=manifest,at=time.time()))
        parent=os.getpid();status=None;pid=None
        def interrupt(sig,frame):
            if pid and os.getpid()==parent:
                try:os.kill(pid,signal.SIGTERM)
                except ProcessLookupError:pass
        previous={sig:signal.signal(sig,interrupt) for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP)}
        try:
            sys.stdout.flush();sys.stderr.flush();pid=os.fork()
            if not pid:
                code=1
                try:code=supervise(guard,servers,plan,rows,b,cfg,pin,start,parent)
                finally:os._exit(code)
            _,status=os.waitpid(pid,0);pid=None
        finally:
            for sig,handler in previous.items():signal.signal(sig,handler)
            first=post(guard,servers)
            rc=None if status is None else os.waitstatus_to_exitcode(status)
            seal(OUT/'first_idle.json',dict(first=first,rc=rc,at=time.time()))
    # Outside the stack: the parent's last descriptors are closed only now.
    clean=all(x['ok'] for x in first);ok=rc==0 and clean
    seal(OUT/'release.json',dict(first_idle=first,rc=rc,locks_closed=all(s.fd.closed for s in servers),seconds=round(time.monotonic()-start,3)))
    progress('released',child_rc=rc,first=[x['ok'] for x in first]);check(ok,'release or run failed')


def launch(plan,rows,b,cfg,pin,manifest):
    check(os.getenv('AGENTCLOUD_SESSION_ID')==q.OWNER and sys.argv[1:]==['launch00',pin,manifest] and not os.path.lexists(OUT),'owner or path')
    start=time.monotonic();os.environ['GIT_OPTIONAL_LOCKS']='0';os.environ['PATH']=str(q.H/'.conda/envs/sglang/bin')+':/usr/local/bin:/usr/bin:/bin'
    check(q.A.resolve()==q.A and S==S.resolve() and 'torch' not in sys.modules,'live preconditions')
    OUT.mkdir(mode=0o700);sync(q.A);put(OUT/'config.toml',b);os.chdir(S)
    try:
        guard=types.ModuleType('a100_service_guard');guard.__file__=str(G)
        exec(compile(read(G,q.GUARD),str(G),'exec'),vars(guard))
        verify_assets();servers=[guard.Server(i) for i in (0,1)]
        for s,k in zip(servers,('llm','verifier')):
            check(cfg[k]['model']==s.model and cfg[k]['base_url']==f'http://127.0.0.1:{s.port}','endpoint')
        hold(guard,servers,plan,rows,b,cfg,pin,manifest,start)
    except BaseException as e:
        seal(OUT/'supervision_failed.json',dict(error=type(e).__name__,at=time.time()));raise
