"""Single-pass ordered V-REAL runner. No retrieval, other protocol data, or response cache."""
from copy import deepcopy
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT.parent / 'wt-p5-verifier-probe-97478af1'
REV = '24fc1ca20baf1652d28d68e633cfdfbdcdf5b8ab'
IN = ROOT.parent / '2026-12-20-competition-p5-97478af1/V-real'
OUT = ROOT / 'data/vr_exec'
HASHES = {'packets.json': '7d5dc759e87152f4af6c29b7f589467759be6b5107a82221750ba41905415e97',
          'blocked.json': 'a98a3b62193d8d71ddb44be2359b45808bedcba67bd46f5912df1adad68452a5'}
MODEL = 'openai/gpt-oss-20b'
SNAP = Path('/home/qiurui96/.cache/huggingface/hub/models--openai--gpt-oss-20b/snapshots/6cee5e81ee83917806bbde320786a8fb61efebee')
PORT, GPU, LIMIT = 31652, 2, 58
ENDPOINT = '/v1/chat/completions'
CMD = ['/home/qiurui96/MedicalHarness/.venv/bin/python', '-B', '-m', 'sglang.launch_server',
       '--model-path', str(SNAP), '--served-model-name', MODEL, '--host', '127.0.0.1', '--port', str(PORT),
       '--dist-init-addr', f'127.0.0.1:{PORT+100}', '--mem-fraction-static', '0.68', '--context-length', '32768',
       '--max-running-requests', '8', '--cuda-graph-max-bs-decode', '8', '--disable-flashinfer-autotune',
       '--disable-prefill-cuda-graph', '--attention-backend', 'triton', '--moe-runner-backend', 'triton',
       '--constrained-json-disable-any-whitespace', '--reasoning-parser', 'gpt-oss']

sys.path.insert(0, str(PROBE))
from medharness import vreal_verifier as vr, p5_role_verifier as p5
sys.path.pop(0)


def check(ok, label):
    if not ok:
        raise ValueError(label)


def sha(raw):
    return sha256(raw).hexdigest()


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()


def put(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as f:
        f.write(raw)


def save(path, data):
    put(path, encode(data) + b'\n')


def load(path):
    return json.loads(path.read_bytes())


def inputs():
    raw = {name: (IN/name).read_bytes() for name in HASHES}
    check({k: sha(v) for k,v in raw.items()} == HASHES, 'input drift')
    packets, blocked = json.loads(raw['packets.json']), json.loads(raw['blocked.json'])
    ids = [p['id'] for p in packets]
    check(len(ids) == len(set(ids)) == 30 and all(isinstance(i,str) and i.strip() for i in ids), 'pair IDs')
    check(len(blocked) == 1 and set(blocked) <= set(ids) and list(blocked.values()) == ['invalid_result_title'], 'block')
    return packets, blocked


def source_hashes():
    check(vr.p5 is p5 and vr.ARMS == ('V0','V2') and vr.PROTOCOL == 'vreal/1.0', 'adapter')
    check(sp.check_output(['git','-C',str(PROBE),'rev-parse','HEAD'], text=True).strip() == REV, 'probe HEAD')
    paths = ['docs/results/vreal/PROTOCOL.md']
    for name, mod in list(sys.modules.items()):
        if name == 'medharness' or name.startswith('medharness.'):
            path = Path(mod.__file__).resolve().relative_to(PROBE)
            check(path.parts[0] == 'medharness' and path.suffix == '.py', 'module provenance')
            paths.append(str(path))
    check({'medharness/vreal_verifier.py', 'medharness/p5_role_verifier.py'} <= set(paths), 'mixed imports')
    result = {}
    for rel in sorted(paths):
        current = (PROBE/rel).read_bytes()
        check(current == sp.check_output(['git','-C',str(PROBE),'show',REV+':'+rel]), 'source drift')
        result[rel] = sha(current)
    return result


def wire(messages, schema, max_tokens):
    check(max_tokens == 1536 and [m['role'] for m in messages] == ['system','user'], 'envelope')
    return dict(model=MODEL, messages=messages, seed=0, temperature=0.0, max_tokens=max_tokens,
                reasoning_effort='low', response_format=dict(type='json_schema',json_schema=dict(name='output', schema=schema)))


def systemless(body):
    other = deepcopy(body)
    other['messages'][0]['content'] = ''
    return encode(other)


class Capture:
    def __init__(self):
        self.bodies = []

    def chat(self, messages, schema, max_tokens):
        self.bodies.append(wire(messages, schema, max_tokens))
        return None, {'finish':'not_run'}


def preblocked(item, arm):
    return dict(id=item['id'], mode='direct' if arm == 'V0' else 'vreal-v2',
                pre=dict(ok=False, flags=['invalid_result_title'], numbers=[]), called=False,
                status='unknown', accepted=False, reason='invalid_result_title', refs=[], links=[],
                binding=None, usage={}, error=None)


def schedule(packets, blocked):
    jobs = []
    for item in packets:
        if item['id'] in blocked:
            continue
        cap = Capture()
        for arm in vr.ARMS:
            row = vr.verify(item, cap, arm)
            check(row['called'], 'unexpected preflight veto')
        first, second = cap.bodies
        check(first['messages'][0]['content'] == p5._DIRECT and second['messages'][0]['content'] == vr.V2_SYSTEM
              and first != second and systemless(first) == systemless(second), 'non-system variation')
        for arm, body in zip(vr.ARMS, cap.bodies, strict=True):
            jobs.append(dict(seq=len(jobs)+1, id=item['id'], arm=arm, wire_sha256=sha(encode(body)),
                             user_sha256=sha(body['messages'][1]['content'].encode()),
                             no_system_sha256=sha(systemless(body))))
    check(len(jobs) == LIMIT, 'request count')
    return jobs


def freeze_spec():
    packets, blocked = inputs()
    scripts = [ROOT/'scripts'/f'vr_exec{suffix}.py' for suffix in ('','_serve','_test')]
    scripts.append(ROOT/'docs/results/vr_exec/PROTOCOL.md')
    for path in scripts:
        check(path.read_bytes() == sp.check_output(['git','-C',str(ROOT),'show','HEAD:'+str(path.relative_to(ROOT))]),
              'unstaged executor')
    return dict(protocol=vr.PROTOCOL, inputs=HASHES, probe=REV, adapter=source_hashes(),
                runner=sp.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip(),
                files={str(p.relative_to(ROOT)):sha(p.read_bytes()) for p in scripts},
                items_sha256=vr._digest(packets), prompt_sha256={'V0':sha(p5._DIRECT.encode()),'V2':sha(vr.V2_SYSTEM.encode())},
                command=CMD, gpu=GPU, endpoint=ENDPOINT, timeout=180, retry=0, limit=LIMIT, order=list(vr.ARMS),
                blocked=blocked, jobs=schedule(packets,blocked))


def lock():
    os.umask(0o077)
    spec = freeze_spec()
    save(OUT/'lock.json', spec)
    (OUT/'lock.json').chmod(0o400)
    print('lock', sha((OUT/'lock.json').read_bytes()), 'calls', len(spec['jobs']))


def locked():
    spec = load(OUT/'lock.json')
    check(spec == freeze_spec(), 'lock mismatch')
    return spec


def public_only(raw, rec):
    # Never serialize a full completion envelope or a reasoning field.
    rec['response_sha256'] = sha(raw)
    data = json.loads(raw)
    usage = data.get('usage') or {}
    rec['usage'] = {k:usage[k] for k in ('prompt_tokens','completion_tokens','total_tokens') if type(usage.get(k)) is int}
    rec['model'] = data.get('model') if isinstance(data.get('model'),str) else None
    choice = data['choices'][0]
    rec['finish'] = choice.get('finish_reason')
    text = choice['message'].get('content')
    check(isinstance(text,str), 'no public content')
    rec['content_sha256'] = sha(text.encode())
    value = json.loads(text)
    check(isinstance(value,dict) and set(value) <= {'status','refs','reason'} and
          all(isinstance(v,str) if k!='refs' else isinstance(v,list) and all(isinstance(r,str) for r in v)
              for k,v in value.items()), 'non-public object')
    rec['first_final_json'] = value
    rec['first_final_text'] = text
    check(rec['model'] == MODEL, 'model mismatch')
    return value


class Client:
    def __init__(self, jobs, proc):
        self.jobs, self.proc, self.count = jobs, proc, 0
        self.target = None
        self.last = None

    def chat(self, messages, schema, max_tokens):
        check(self.count < LIMIT and self.count < len(self.jobs), 'hard limit')
        job = self.jobs[self.count]
        raw = encode(wire(messages,schema,max_tokens))
        check((job['id'],job['arm']) == self.target and sha(raw) == job['wire_sha256'], 'request not locked')
        self.count += 1
        name = f'{self.count:03d}.json'
        put(OUT/'wire'/name, raw)
        rec = dict(**job, start=time.time(), http=None, error=None, finish=None, usage={},
                   first_final_json=None, attempted=False)
        self.last = rec
        t0 = time.monotonic()
        conn = HTTPConnection('127.0.0.1', PORT, timeout=180)
        value = None
        try:
            import psutil
            check(self.proc.returncode is None and any(c.laddr == ('127.0.0.1',PORT) and c.status == 'LISTEN'
                  for c in psutil.Process(self.proc.pid).net_connections(kind='tcp')), 'lost listener')
            rec['attempted'] = True
            conn.request('POST', ENDPOINT, raw, {'Content-Type':'application/json'})
            resp = conn.getresponse()
            rec['http'] = resp.status
            payload = resp.read()
            if resp.status != 200:
                rec['response_sha256'] = sha(payload)
                rec['error'] = 'HTTP_'+str(resp.status)
            else:
                value = public_only(payload, rec)
        except (OSError, HTTPException, ValueError, KeyError, IndexError, TypeError, AttributeError, psutil.Error) as exc:
            rec['error'] = type(exc).__name__
        finally:
            conn.close()
            rec['seconds'] = time.monotonic()-t0
            save(OUT/'first'/name,rec)
        return value, dict(model=rec.get('model'), finish=rec['finish'], seconds=rec['seconds'],
                           prompt=rec['usage'].get('prompt_tokens'), completion=rec['usage'].get('completion_tokens'),
                           error=rec['error'])


def run(spec, proc):
    packets, blocked = inputs()
    client = Client(spec['jobs'], proc)
    result = {k:spec[k] for k in ('protocol','items_sha256','prompt_sha256')}
    result['pairs'] = []
    for i, item in enumerate(packets):
        pair = dict(id=item['id'], item_sha256=vr._digest(item))
        for arm in vr.ARMS:
            if item['id'] in blocked:
                row = preblocked(item, arm)
            else:
                client.target = (item['id'],arm)
                before = client.count
                row = vr.verify(item, client, arm)
                check(client.count == before+1 and row['called'], 'attempt drift')
                if not client.last['attempted']:
                    row['called'] = False
                if client.last['error'] or client.last['finish'] != 'stop':
                    check(not row['accepted'], 'failed call accepted')
            pair[arm] = row
        save(OUT/'pairs'/f'{i+1:02d}.json',pair)
        result['pairs'].append(pair)
    check(client.count == LIMIT, 'final count')
    save(OUT/'results.json', result)


def seal():
    spec = locked()
    result = load(OUT/'results.json')
    packets, blocked = inputs()
    check([x['id'] for x in result['pairs']] == [p['id'] for p in packets], 'order')
    for i, pair in enumerate(result['pairs']):
        check(pair == load(OUT/'pairs'/f'{i+1:02d}.json'), 'pair persistence')
        if pair['id'] in blocked:
            check(all(pair[a] == preblocked(packets[i],a) for a in vr.ARMS), 'preblock')
    rows = []
    for job in spec['jobs']:
        name = f"{job['seq']:03d}.json"
        record = load(OUT/'first'/name)
        check(all(record[k] == v for k,v in job.items()) and sha((OUT/'wire'/name).read_bytes()) == job['wire_sha256'], 'wire')
        rows.append(record)
    cost = dict(slots=len(rows), attempts=sum(r['attempted'] for r in rows),
                prompt=sum(r['usage'].get('prompt_tokens',0) for r in rows),
                completion=sum(r['usage'].get('completion_tokens',0) for r in rows),
                missing_usage=sum(not {'prompt_tokens','completion_tokens'} <= r['usage'].keys() for r in rows),
                errors=sum(bool(r['error']) for r in rows), truncations=sum(r['finish']=='length' for r in rows),
                seconds=sum(r['seconds'] for r in rows), window=rows[-1]['start']+rows[-1]['seconds']-rows[0]['start'])
    save(OUT/'cost.json',cost)
    files = sorted(p for pat in ('*.json','wire/*.json','first/*.json','pairs/*.json','runtime/*/*.json') for p in OUT.glob(pat))
    save(OUT/'manifest.json',{str(p.relative_to(OUT)):sha(p.read_bytes()) for p in files})
    for p in [*files, OUT/'manifest.json']:
        p.chmod(0o400)
    print('cost',cost)
    for n in ('results.json','manifest.json','cost.json'):
        print(n,sha((OUT/n).read_bytes()))
