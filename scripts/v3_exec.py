"""Ordered V3/1.0 execution. Serialize schema and public first finals in insertion order."""
from copy import deepcopy
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
import itertools
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT.parent / 'wt-p5-verifier-probe-97478af1'
REV = '8e341bb837fe97bbfa7b216e8ca2a7a4a83aa2a5'
INPUT = ROOT.parent / '2026-12-20-competition-p5-97478af1/V3/packets.json'
EXPECTED = '8be475d62f562d36a8fe404b4ef05a4fdefe029857377969252a62a8c4b34b62'
OUT = ROOT/'data/v3_exec'
ARMS = ('V0','V3','V3C')
ORDERS = list(itertools.permutations(ARMS))
MODEL = 'openai/gpt-oss-20b'
SNAP = Path('/home/qiurui96/.cache/huggingface/hub/models--openai--gpt-oss-20b/snapshots/6cee5e81ee83917806bbde320786a8fb61efebee')
PORT, GPU, LIMIT = 31652, 2, 108
ENDPOINT = '/v1/chat/completions'
CMD = ['/home/qiurui96/MedicalHarness/.venv/bin/python', '-B', '-m', 'sglang.launch_server',
       '--model-path', str(SNAP), '--served-model-name', MODEL, '--host', '127.0.0.1', '--port', str(PORT),
       '--dist-init-addr', f'127.0.0.1:{PORT+100}', '--mem-fraction-static', '0.68', '--context-length', '32768',
       '--max-running-requests', '8', '--cuda-graph-max-bs-decode', '8', '--disable-flashinfer-autotune',
       '--disable-prefill-cuda-graph', '--attention-backend', 'triton', '--moe-runner-backend', 'triton',
       '--constrained-json-disable-any-whitespace', '--reasoning-parser', 'gpt-oss']

sys.path.insert(0,str(PROBE))
from medharness import v3_evidence_challenge as v3, p5_role_verifier as p5
sys.path.pop(0)


def check(ok, label):
    if not ok:
        raise ValueError(label)


def sha(raw):
    return sha256(raw).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',',':'), allow_nan=False).encode()


def unique(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs), 'duplicate keys')
    return result


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique)


def load(path):
    return parse(path.read_bytes())


def put(path, raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:
        f.write(raw)


def save(path, value):
    put(path, encode(value)+b'\n')


def inputs():
    raw = INPUT.read_bytes()
    check(sha(raw) == EXPECTED, 'input drift')
    items = parse(raw)
    check(type(items) is list and len(items) == len({x['id'] for x in items}) == 36 and
          all(type(x['id']) is str and x['id'].strip() for x in items), 'IDs')
    return items


def provenance():
    check(v3.p5 is p5 and v3.PROTOCOL == 'v3-evidence/1.0', 'mixed adapter')
    check(sp.check_output(['git','-C',str(PROBE),'rev-parse','HEAD'],text=True).strip() == REV,'probe HEAD')
    paths = ['docs/results/v3_evidence_challenge/PROTOCOL.md']
    for name,mod in list(sys.modules.items()):
        if name == 'medharness' or name.startswith('medharness.'):
            path = Path(mod.__file__).resolve().relative_to(PROBE)
            check(path.parts[0]=='medharness' and path.suffix=='.py','import path')
            paths.append(str(path))
    check({'medharness/v3_evidence_challenge.py','medharness/p5_role_verifier.py'} <= set(paths),'provenance')
    result = {}
    for rel in sorted(paths):
        raw = (PROBE/rel).read_bytes()
        check(raw == sp.check_output(['git','-C',str(PROBE),'show',REV+':'+rel]),'probe drift')
        result[rel] = sha(raw)
    return result


def wire(messages,schema,max_tokens):
    check([m['role'] for m in messages] == ['system','user'] and max_tokens==1536,'envelope')
    return dict(model=MODEL,messages=messages,seed=0,temperature=0.0,max_tokens=max_tokens,
                reasoning_effort='low',response_format=dict(type='json_schema',json_schema=dict(name='output',schema=schema)))


def no_system(body):
    other = deepcopy(body)
    other['messages'][0]['content'] = ''
    return encode(other)


class Capture:
    def __init__(self):
        self.bodies=[]

    def chat(self,messages,schema,max_tokens):
        self.bodies.append(wire(messages,schema,max_tokens))
        return None, {'finish':'not_run'}


def schedule(items):
    jobs=[]
    for i,item in enumerate(items):
        order = ORDERS[i%6]
        cap = Capture()
        pair = v3.replay([item],cap,arms=order)['pairs'][0]
        check(len(cap.bodies)==3 and all(pair[a]['called'] for a in order),'unexpected preflight rejection')
        bodies = dict(zip(order,cap.bodies,strict=True))
        check(len({encode(b['messages'][1]) for b in cap.bodies})==1,'user drift')
        check(no_system(bodies['V3']) == no_system(bodies['V3C']) and bodies['V3']!=bodies['V3C'],'control drift')
        for arm in order:
            body = bodies[arm]
            schema = body['response_format']['json_schema']['schema']
            if arm == 'V0':
                check(body['messages'][0]['content']==p5._DIRECT and
                      list(schema['properties'])==['status','refs','reason'],'direct drift')
            else:
                inner = schema['properties']['challenge']
                check(list(schema['properties'])==schema['required']==['challenge','status'] and
                      list(inner['properties'])==inner['required']==['fragment','refs','fact','relation'],'schema order')
                check(body['messages'][0]['content']==v3._COMMON.format(focus=v3._FOCUS[arm]),'focus')
            meta = pair['wire'][arm]
            check(meta['schema_sha256']==sha(encode(schema)) and
                  meta['user_sha256']==sha(body['messages'][1]['content'].encode()),'adapter digest')
            jobs.append(dict(seq=len(jobs)+1,index=i,id=item['id'],arm=arm,wire=meta,
                             wire_sha256=sha(encode(body)),systemless_sha256=sha(no_system(body))))
    check(len(jobs)==LIMIT,'schedule size')
    return jobs


def spec():
    items = inputs()
    paths = ['scripts/v3_exec.py','scripts/v3_exec_serve.py','scripts/v3_exec_test.py','docs/results/v3_exec/PROTOCOL.md']
    files = {}
    for rel in paths:
        raw = (ROOT/rel).read_bytes()
        check(raw==sp.check_output(['git','-C',str(ROOT),'show','HEAD:'+rel]), 'runner not committed')
        files[rel]=sha(raw)
    return dict(protocol=v3.PROTOCOL,probe=REV,adapter=provenance(),input_sha256=EXPECTED,
                items_sha256=v3._digest(items),runner=sp.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip(),
                files=files,command=CMD,endpoint=ENDPOINT,gpu=GPU,limit=LIMIT,retries=0,timeout=180,
                permutations=[list(o) for o in ORDERS],jobs=schedule(items))


def lock():
    os.umask(0o077)
    save(OUT/'lock.json',spec())
    (OUT/'lock.json').chmod(0o400)
    print('lock',sha((OUT/'lock.json').read_bytes()))


def locked():
    cfg = load(OUT/'lock.json')
    check(encode(cfg)==encode(spec()),'execution drift')
    return cfg


def public_only(payload,rec):
    rec['response_sha256']=sha(payload)
    envelope = parse(payload)
    usage = envelope.get('usage') or {}
    rec['usage']={k:usage[k] for k in ('prompt_tokens','completion_tokens','total_tokens') if type(usage.get(k)) is int}
    rec['model']=envelope.get('model') if type(envelope.get('model')) is str else None
    choice=envelope['choices'][0]
    rec['finish']=choice.get('finish_reason')
    text=choice['message'].get('content')
    check(type(text) is str,'missing content')
    rec['content_sha256']=sha(text.encode())
    value=parse(text)
    # Only check disclosure shape here, NEVER canonicalize the model's field order.
    allowed={'status','refs','reason'} if rec['arm']=='V0' else {'challenge','status'}
    check(type(value) is dict and set(value)<=allowed,'private outer field')
    if 'challenge' in value:
        c=value['challenge']
        check(type(c) is dict and set(c)<={'fragment','refs','fact','relation'},'private challenge field')
    for obj in (value,value.get('challenge',{})):
        for k,v in obj.items():
            if k!='challenge':
                check((type(v) is list and all(type(r) is str for r in v)) if k=='refs' else type(v) is str,'nonpublic field')
    rec['first_final_text']=text
    rec['first_final_json']=value
    check(rec['model']==MODEL,'wrong model')
    return value


class Client:
    def __init__(self,jobs,proc):
        self.jobs,self.proc,self.count=jobs,proc,0
        self.index=None
        self.last=None

    def chat(self,messages,schema,max_tokens):
        check(self.count<min(LIMIT,len(self.jobs)),'hard ceiling')
        job=self.jobs[self.count]
        raw=encode(wire(messages,schema,max_tokens))
        check(job['index']==self.index and sha(raw)==job['wire_sha256'],'dispatch drift')
        self.count+=1
        name=f'{self.count:03d}.json'
        put(OUT/'wire'/name,raw)
        rec=dict(**job,start=time.time(),attempted=False,http=None,finish=None,error=None,usage={},first_final_json=None)
        self.last=rec
        t0=time.monotonic()
        conn=HTTPConnection('127.0.0.1',PORT,timeout=180)
        value=None
        try:
            import psutil
            check(self.proc.returncode is None and any(c.laddr==('127.0.0.1',PORT) and c.status=='LISTEN'
                  for c in psutil.Process(self.proc.pid).net_connections(kind='tcp')),'lost listener')
            rec['attempted']=True
            conn.request('POST',ENDPOINT,raw,{'Content-Type':'application/json'})
            resp=conn.getresponse()
            rec['http']=resp.status
            payload=resp.read()
            if resp.status==200:
                value=public_only(payload,rec)
            else:
                rec['response_sha256']=sha(payload)
                rec['error']='HTTP_'+str(resp.status)
        except (OSError,HTTPException,ValueError,IndexError,KeyError,TypeError,AttributeError,psutil.Error) as exc:
            rec['error']=type(exc).__name__
        finally:
            conn.close()
            rec['seconds']=time.monotonic()-t0
            save(OUT/'first'/name,rec)
        return value,dict(model=rec.get('model'),finish=rec['finish'],seconds=rec['seconds'],error=rec['error'],
                          prompt=rec['usage'].get('prompt_tokens'),completion=rec['usage'].get('completion_tokens'))


def run(cfg,proc):
    items=inputs()
    client=Client(cfg['jobs'],proc)
    result=dict(protocol=v3.PROTOCOL,items_sha256=cfg['items_sha256'],pairs=[])
    for i,item in enumerate(items):
        client.index=i
        order=ORDERS[i%6]
        pair=v3.replay([item],client,arms=order)['pairs'][0]
        check(client.count==3*(i+1) and list(pair['wire'])==list(order),'attempt order')
        for j,arm in enumerate(order):
            job=cfg['jobs'][i*3+j]
            check(pair['wire'][arm]==job['wire'] and pair[arm]['called'],'metadata mismatch')
        save(OUT/'pairs'/f'{i+1:02d}.json',pair)
        result['pairs'].append(pair)
    check(client.count==LIMIT,'incomplete batch')
    save(OUT/'results.json',result)


def cost(rows):
    return dict(slots=len(rows),attempts=sum(r['attempted'] for r in rows),http200=sum(r['http']==200 for r in rows),
                finals=sum(r['first_final_json'] is not None for r in rows),
                prompt=sum(r['usage'].get('prompt_tokens',0) for r in rows),
                completion=sum(r['usage'].get('completion_tokens',0) for r in rows),
                missing_usage=sum(not {'prompt_tokens','completion_tokens'}<=r['usage'].keys() for r in rows),
                errors=sum(bool(r['error']) for r in rows),truncations=sum(r['finish']=='length' for r in rows),
                seconds=sum(r['seconds'] for r in rows),window=rows[-1]['start']+rows[-1]['seconds']-rows[0]['start'],
                chars={k:sum(r['wire'][k+'_chars'] for r in rows) for k in ('system','user','schema')})


def seal():
    cfg=locked()
    result=load(OUT/'results.json')
    items=inputs()
    check([p['id'] for p in result['pairs']]==[x['id'] for x in items],'pair order')
    records=[]
    for i,pair in enumerate(result['pairs']):
        check(encode(pair)==encode(load(OUT/'pairs'/f'{i+1:02d}.json')) and pair['item_sha256']==v3._digest(items[i]),'item')
        check(list(pair['wire'])==list(ORDERS[i%6]),'rotation')
        for offset,arm in enumerate(ORDERS[i%6]):
            job=cfg['jobs'][3*i+offset]
            name=f"{job['seq']:03d}.json"
            rec=load(OUT/'first'/name)
            check(all(rec[k]==v for k,v in job.items()) and job['arm']==arm,'first binding')
            check(sha((OUT/'wire'/name).read_bytes())==job['wire_sha256'],'wire hash')
            if rec['first_final_json'] is not None:
                text=rec['first_final_text']
                check(sha(text.encode())==rec['content_sha256'] and encode(parse(text))==encode(rec['first_final_json']),'final order')
            if rec['error'] or rec['finish']!='stop' or pair[arm]['error']:
                check(not pair[arm]['accepted'],'invalid accepted')
            records.append(rec)
    stats=cost(records)
    save(OUT/'cost.json',dict(total=stats,by_arm={a:cost([r for r in records if r['arm']==a]) for a in ARMS}))
    files=sorted(p for pat in ('*.json','wire/*.json','first/*.json','pairs/*.json','runtime/*/*.json') for p in OUT.glob(pat))
    save(OUT/'manifest.json',{str(p.relative_to(OUT)):sha(p.read_bytes()) for p in files})
    for p in [*files,OUT/'manifest.json']:
        p.chmod(0o400)
    check(all(sha((OUT/k).read_bytes())==v for k,v in load(OUT/'manifest.json').items()),'seal drift')
    print('transport',stats)
    for n in ('results.json','manifest.json','cost.json','lock.json'):
        print(n,sha((OUT/n).read_bytes()))
