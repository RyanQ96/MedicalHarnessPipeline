"""GPT-only continuation for a verified TCPStore startup failure before any GPT attempt."""
import argparse
from pathlib import Path
import os
import socket
import subprocess
from time import time
from unittest.mock import patch

from scripts import writer_delivery_run as run
from scripts.p5_blind import load, require, seal

BASE = run.OUT
RECOVERY = BASE/'admission_continuation'
PORT = 31162
LOCK = '6fb7038ba9013312fa1f0189dc07021a0dfbe3405d2277784f1684be29169a03'
PLAN = '723021a5f388ecfe2837050ec8d179ce5c8008707a89d22183e74b54e2a145a9'
WRITERS = '25a77e8ed0d148b4bdff751af6b5db74c39e5754e15fe8d2ff3334ef7e3f21f0'
EXECUTION = '82a289968842b5561d85ae0b3e946691012d875dbee261adb25bd13c13e00311'
PRIOR = {
    'plan.json': PLAN, 'writers.lock': WRITERS,
    'start.lock': '0e7b925c47487ded48455d77b664f16f70d9edb9f313374ff59940f92425451e',
    'service/1/complete.json': 'd64b4b78ef2e4ec7cd22dcf005089fd589c66d88c4538035519a8e958b6c8eee',
    'service/2/g1/start.json': '7b6a700961cbb99412fca074131831e90e882094f477274bf44772e44743167d',
    'service/2/g1/stop.json': 'bc3c27f970d6d63de73d45ee9bd98533ec3984f50ee0499983a2fd1291cf6f2a',
    'service/2/g1/startup-error.log': 'b79274cebfa13eff3452d17a2a2c0474b8faa2603c9991c2a2cc947636db3002',
}


def original_files(base):
    names = [f'{i}.{k}.write' for i in range(1, 7) for k in run.schedule(i)]
    values = load(base/'writers.lock')
    require(set(names) == set(values) == set(load(base/'plan.json')['requests']), 'Writer inventory')
    files = {}
    for tag in names:
        for ext, key in [('json','response'), ('request','request'), ('start','start')]:
            fn = tag+'.'+ext
            files[fn] = run.digest(base/'calls'/fn)
            require(files[fn] == values[tag][key], 'Changed Writer file')
    return files


def continuation_guard(base):
    files = original_files(base)
    require({p.name for p in (base/'calls').iterdir()} == set(files), 'Prior non-Writer attempt')
    require(not any((base/name).exists() for name in ('service/2/g1/ready.json','service/2/complete.json',
                'outputs','results.lock','closed.json','admission_continuation')),'Already started or complete')
    return files


def empty_ports():
    first = int(Path('/proc/sys/net/ipv4/ip_local_port_range').read_text().split()[0])
    for port in (PORT, PORT+100):
        require(port < first, 'Ephemeral port')
        peers = subprocess.check_output(['ss','-Htan',f'( sport = :{port} or dport = :{port} )'], timeout=10)
        require(not peers.strip(), 'Existing TCP activity at selected port')
        for family, address in [(socket.AF_INET, '127.0.0.1'), (socket.AF_INET6, '::1')]:
            with socket.socket(family, socket.SOCK_STREAM) as probe:
                probe.bind((address,port))


def continue_gpt(items,cfg,lock,folder):
    # All call files stay under the old root. Only the new service's private
    # lifetime moves. In particular, never invoke the original live execute().
    ledger = run.Calls(folder/'calls',lock)
    called = set()
    def job(submit):
        def once(label,raw,body):
            require(label.split('.')[-1] in ('local','whole') and body['model']==run.GPT
                    and label not in called and len(called)<24,'Admission only')
            called.add(label)
            return submit(label,raw,body)
        return run.admissions(items,cfg,ledger,once)
    with patch.object(run,'OUT',folder/'admission_continuation'), patch.dict(run.PORTS,{run.GPT:PORT}):
        actual = run.serve(run.GPT,2,job)
    require(len(ledger.seen)==len(called)+12 and ledger.cap<=98304,'Budget drift')
    return actual, ledger


def main():
    os.umask(0o077)
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('mode',choices=['check','dispatch','replay'])
    cli.add_argument('--source',required=True,type=Path)
    cli.add_argument('--supplement-sha',required=True)
    args=cli.parse_args()
    manifest=run.PAPER/'continuation.sha256'
    require(run.digest(manifest)==args.supplement_sha and run.digest(run.PAPER/'execution.sha256')==EXECUTION,
            'Code commitments')
    for row in manifest.read_text().splitlines():
        expected,name=row.split()
        require(run.digest(run.ROOT/name)==expected,'Supplement drift')
    require(all(run.digest(BASE/k)==v for k,v in PRIOR.items()),'Original evidence drift')
    items,cfg=run.plan(args.source,LOCK)
    locked=load(BASE/'plan.json')
    if args.mode=='replay':
        run.execute(items,cfg,False)
        seal(RECOVERY/'complete.lock',dict(writers=WRITERS,results=run.digest(BASE/'results.lock'),
             supplement=args.supplement_sha,port=PORT),True)
        return
    files=continuation_guard(BASE)
    empty_ports()
    print('12 locked Writer attempts; no GPT attempts; ports checked IPv4 and IPv6. No replacement Writers.')
    if args.mode=='check':
        return
    RECOVERY.mkdir(mode=0o700)
    seal(RECOVERY/'start.lock',dict(at=time(),prior=PRIOR,first=files,port=PORT,supplement=args.supplement_sha))
    actual,ledger=continue_gpt(items,cfg,locked,BASE)
    require(files==original_files(BASE),'Changed first attempt')
    replay=run.Calls(BASE/'calls',locked)
    require(run.admissions(items,cfg,replay)==actual and ledger.seen==replay.seen,'Replay changed result')
    seal(BASE/'closed.json',dict(end=time(),supplement=args.supplement_sha))
    for i,output in enumerate(actual,1):
        seal(BASE/f'outputs/{i}.json',output)
    order=[f'{i}.{k}.write' for i in range(1,7) for k in run.schedule(i)]
    order.extend(t for t in ledger.seen if not t.endswith('.write'))
    names=['start.lock','closed.json','plan.json','writers.lock']+[f'outputs/{i}.json' for i in range(1,7)]
    seal(BASE/'results.lock',dict(files={f:run.digest(BASE/f) for f in names},calls=ledger.seen,
             order=order,reserved=ledger.cap))
    run.execute(items,cfg,False)
    seal(RECOVERY/'complete.lock',dict(writers=WRITERS,results=run.digest(BASE/'results.lock'),
         supplement=args.supplement_sha,port=PORT))


if __name__=='__main__':
    main()
