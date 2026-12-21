"""Freeze balanced-length public upstream shards, independent of predictions or scores."""
from pathlib import Path
import argparse
import os
from scripts.b1_intake import B1, LOCK, load
from scripts.benchmark_registry import ROOT, check, encode, file_hash, unpack, sha, publish
from medharness import benchmark_metrics as bm

OUTPUT = ROOT/'data/b1-public/held'
PARTS = [('part1',0,36),('part2',36,72),('part3',72,110)]


def make():
    m = load(B1/'manifest.json',LOCK)
    files = {}
    doc = dict(benchmark=LOCK, groups={}, order='MH-B1-dispatch-v1|<exact text> SHA256, id tie-break; samples in original order')
    seen=set()
    for tag in ('confirm','sample'):
        f = B1/tag/'questions.jsonl'
        check(file_hash(f)==m['batches'][tag]['questions_sha256'],'source changed')
        data = unpack(f.read_bytes())
        check(len(data)==m['batches'][tag]['questions'],'wrong count')
        for q in data:
            check(set(q)=={'info_need_id','info_need'} and q['info_need_id'] not in seen, 'excess or duplicate fields')
            seen.add(q['info_need_id'])
        if tag=='confirm':
            data.sort(key=lambda q:(sha(('MH-B1-dispatch-v1|'+q['info_need']).encode()), q['info_need_id']))
        for key,start,end in (PARTS if tag=='confirm' else [('sample',0,6)]):
            shard=data[start:end]
            body=encode(shard)
            check(len(shard)==end-start,'short shard')
            files[f'{key}/questions.jsonl']=body
            doc['groups'][key]=dict(batch=tag,n=len(shard),sha256=sha(body))
    check(len(seen)==sum(v['n'] for v in doc['groups'].values())==116,'split mismatch')
    files['shards.lock']=(bm._json(doc)+'\n').encode()
    return files


if __name__=='__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['create','check'])
    args=parser.parse_args()
    files=make()
    publish(files,OUTPUT,verify=args.action=='check')
    for name, data in files.items():
        print(name,len(data.splitlines()),sha(data))
