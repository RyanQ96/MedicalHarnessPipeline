"""Fresh R1 audit root: actual Dev A exports, no regeneration, no overwriting v1.1."""
from pathlib import Path
import os
from scripts import b1_intake as bi, q1_readers as q
from scripts.benchmark_registry import ROOT, file_hash, check, encode, unpack
from medharness import benchmark_metrics as bm, export

H=ROOT/'data/assessment/R1'
T=ROOT.parent/'wt-preserve-writer-127b17f6'
SOURCE=T/'data/preserve/devA'
WRITER=T/'data/preserve_writer/devA'
PROTOCOL='e25e2b403a1269a3b181929efa42a7100d18a81e30167489e0c24a6beeee9210'
S2='023dfc254e771e27042fc6014852e3fff4ed39b779be0ec44eb7a7694cbdb98c'
ORIG='dd663d10108e0baa5ce05bab61cd22fcd222a7afd299a271453c593d37662c4e'
COMPLETE='913c7d44f3fe9850bf5315e07285cf69418d9d85ead952f0de88f77891b909af'
PLAN='d11cd875b9a8c8767687d4438368e4de9485e789119ec6fc66f1c7d24dc6c834'


def extract(answer,docs):
    """Only project the two verified fields printed in the actual reference lines."""
    body,sep,reftext=answer['response_str'].partition('\nReferences\n')
    check(sep and body==' '.join(export._with_marker(s['text'],s['supported_citations']) for e in answer['sentences'] for s in e.values()),'export text drift')
    result={}
    for line,ref in zip(reftext.splitlines(),answer['references'],strict=True):
        n=ref['reference_id'];ident=ref['record_id'];check(n not in result and ident.strip(),'nonunique ref')
        matches=[v for v in docs.values()if export.record_id(v)==ident and f'[{n}] '+export.citation(v)==line]
        check(len(matches)==1,'missing or ambiguous bibliographic row')
        doc=matches[0];title=(doc['title']or '').rstrip('.');year=doc.get('year')or None
        check(title and title in line and (year is None or type(year)is int and str(year) in line),'unprinted field')
        result[n]=dict(title=title,year=year)
    check(set(result)=={k for s in answer['sentences'] for e in s.values() for k in e['supported_citations']},'unreferenced label')
    return result


def records():
    check(file_hash(ROOT/'docs/benchmark/R1-transfer.md')==PROTOCOL,'changed protocol')
    s=bm._read_lock(H.parent/'qualification/qualified.lock');check(s['sha256']==S2 and s['report']['full_submission']['candidates']==['J1','J2'],'qualification drift')
    packet,_,files=bi.intake(SOURCE,WRITER,'devA',COMPLETE,ORIG,PLAN)
    ledger=bi.load(SOURCE/'original.lock',ORIG)
    originals={k:unpack(f.read_bytes())for k,f in files.items()}
    gold=unpack((bi.B1/'devA/gold.jsonl').read_bytes());rows=[];mapping={}
    for i,g in enumerate(gold):
        qid=g['qid'];file='run/traces/'+qid+'.json';docs=bi.load(SOURCE/'original'/file,ledger[file])['docs']
        for arm,answers in originals.items():
            a=answers[i];check(a['metadata']['info_need_id']==qid and not g.get('excluded_nuggets'),'not a full target set')
            uid=bm._digest(['R1',arm,qid]);mapped=dict(a,metadata=dict(a['metadata'],info_need_id=uid))
            row=dict(qid=uid,family=qid,question=g['question'],nuggets=g['nuggets'],conflicts=g['conflicts'],answer=mapped,bibliography=extract(a,docs))
            check(bm._project(a,g['question'])[0]=={k:v for k,v in q.views(row)[1].items()if k!='bibliography'},'projection drift')
            rows.append(row);mapping[uid]=dict(arm=arm,qid=qid,raw=bm._digest(a),order=i)
    check(len(rows)==len(mapping)==24,'wrong denominator')
    return rows,dict(parent=S2,protocol=PROTOCOL,source=packet['signed'],gold=file_hash(bi.B1/'devA/gold.jsonl'),mapping=mapping,
                     cases=bm._sha(encode(rows)),impl=q.code(),adapter=file_hash(Path(__file__)))


def stage():
    os.umask(0o077); rows,info=records();H.mkdir(mode=0o700,exist_ok=False)
    bm._publish(H/'cases.jsonl',encode(rows));manifest=bm._seal(H/'transfer.lock',info);print(manifest['sha256'],manifest['cases'])
    for setup,task in [('J1','direct'),('J2','inventory')]:
        for rep in ('r1','r2'):
            rec=q.stage(H/setup/rep,task,rows,size=5)
            print(setup,rep,rec['sha256'],[len(a['ids'])for a in rec['rooms']])


if __name__=='__main__':stage()
