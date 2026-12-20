"""One supervised continuation after an authenticated pre-ready executable lookup failure.

Only the data directory and the child compiler lookup change. The controller, input
states, past calls, planned wire digests, endpoint and charge ceiling stay fixed.
"""
from argparse import ArgumentParser
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch
from time import time

from scripts import rebind_delivery as trial
from scripts.p5_blind import require, seal, load

FIRST=trial.DATA
FRESH=trial.ROOT/'data/rebind_continuation'
AUTH=trial.ROOT/'data/rebind_continuation.lock'
BIN=Path('/home/qiurui96/.conda/envs/sglang/bin')
PY='/home/qiurui96/MedicalHarness/.venv/bin/python'
CODE='fe5f48fc712a8760b908ceab0d809f9d6aac29bf3b97ac23521b153795229e04'
PLAN='78c978611854011e9e941c09e2c3dc3a491aae31f58ae2a08dab3b7d8a97b438'
DIGESTS={
    'plan.json':PLAN,
    'start.lock':'925d60f35fabdd404ae5b81f709906d679ac1ef30d1c7aa72244ff041945b6fa',
    'service/2/g1/start.json':'e8c510cf813e9daa67ca8231000cba6b0a961c8b894a82b10f226c5708b8ee04',
    'service/2/g1/stop.json':'f6db59d047c6cd04d29e0792afb21a2d4e4ccf6ce41bd0e7c1570d4a47b1c7c2',
    'service/2/g1/startup-error.log':'b33dff18f0102523e57b83b5ce14b7b38f8c20cc97e0b8318753513ca59d6afa',
}


def prior():
    require({f.name for f in FIRST.iterdir()}=={'start.lock','plan.json','service'},'unexpected prior calls')
    for name,sha in DIGESTS.items():
        require(trial.run.digest(FIRST/name)==sha,'prior receipt drift')
    folder=FIRST/'service/2/g1'
    require(not (folder/'ready.json').exists() and not (folder.parent/'complete.json').exists(),'prior service was ready')
    require("FileNotFoundError: [Errno 2] No such file or directory: 'ninja'" in (folder/'startup-error.log').read_text(),'failure mismatch')
    require(load(FIRST/'start.lock')['plan']==PLAN and load(folder/'stop.json')['time']>load(folder/'start.json')['time'],'wrong attempt')
    return load(folder/'start.json')['cmd']


def compiler_check():
    os.environ['PATH']=str(BIN)+os.pathsep+os.environ['PATH']
    require(all(os.environ.get(key)=='1' for key in ('HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE')),'offline required')
    with TemporaryDirectory()as temp:
        runtime=trial.run.supervisor._runtime(Path(temp))
        runtime.PORTS={trial.run.GPT:trial.PORT}
        cmd,env=runtime._launch_args(trial.run.GPT,Path(temp),'GPU-a46a2191-81d1-e825-0f8d-5c74a20b9795')
        require(cmd==prior() and cmd[0]==PY,'changed command')
        paths={}
        for exe in ('ninja','nvcc','ptxas'):
            name=shutil.which(exe,path=env['PATH'])
            require(name==str(BIN/exe),'unexpected '+exe)
            result=subprocess.run([name,'--version'],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=True,timeout=15,text=True)
            paths[exe]=[name,result.stdout.strip().splitlines()[-1]]
        require(trial.run.digest(BIN/'ninja')=='08639e194fffa7f08b259fc4abfa4803aff66b64de52549cee42ec527d55cea6','ninja changed')
        return paths


def main():
    os.umask(0o077)
    cli=ArgumentParser()
    cli.add_argument('mode',choices=['check','continue-once','replay'])
    cli.add_argument('--supplement',required=True)
    cli.add_argument('--plan',required=True)
    args=cli.parse_args()
    require(args.plan==PLAN and trial.run.digest(Path(__file__))==args.supplement,'wrong plan or supplement')
    prior()
    paths=compiler_check()
    settings=trial.inputs(CODE)
    seal(FIRST/'plan.json',settings[1],True)
    proof=dict(supplement=args.supplement,prior=DIGESTS,compiler=paths,original=trial.ORIGINAL,plan=PLAN)
    if args.mode=='check':
        require(not FRESH.exists() and not AUTH.exists(),'not a fresh continuation')
        for kwargs in ({},dict(local=False),dict(whole=False),dict(invalid=True)):
            trial.simulate(settings,**kwargs)
        print('Confirmed pre-ready failure and zero calls; identical plan, child CLI and four offline simulations.',paths)
        return
    live=args.mode=='continue-once'
    if live:
        require(not FRESH.exists() and not AUTH.exists(),'continuation spent')
        with patch.object(trial.ports,'PORT',trial.PORT):
            trial.ports.empty_ports()
        seal(AUTH,dict(start=time(),guard=proof))
    require(load(AUTH)['guard']==proof,'continuation guard changed')
    seal(FRESH/'plan.json',settings[1],not live)
    require(trial.run.digest(FRESH/'plan.json')==PLAN,'changed dispatch')
    with patch.object(trial,'DATA',FRESH):
        trial.execute(settings,live)
    prior()
    seal(FRESH/'complete.lock',dict(first=DIGESTS,guard=trial.run.digest(AUTH),results=trial.run.digest(FRESH/'results.lock')),not live)
    print('Continuation complete:',trial.run.digest(FRESH/'complete.lock'))


if __name__=='__main__':
    main()
