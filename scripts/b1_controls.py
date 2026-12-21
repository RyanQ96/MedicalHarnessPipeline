"""B1 independent preflight: invented cases only, before scoring any real response."""
from pathlib import Path
import json
import os
import sys

from medharness import benchmark_metrics as bm
from scripts.benchmark_draw import ROOT, encode, sha
from scripts.benchmark_registry import check

OUT = ROOT/'data/assessment/B1-calibration'
TAG = 'B1-file-blind-v1'

# Questions, scorable facts, submitted sentences, excerpt texts and expected *scorable* facts.
# The answer-side claim count is deliberately not imposed on the blinded annotator.
CASES = [
    ('How long did the two groups in Ecru remain symptom-free?',
     ['In Ecru the median symptom-free durations were 12 days on Z and 9 days on placebo.'],
     [('In Ecru, the median symptom-free duration on Z was 12 days.', [1]),
      ('For the placebo arm of Ecru, the corresponding median was nine days.', [1])],
     ['In Ecru the median symptom-free period was 12 days with Z and 9 days with placebo.'], [1]),
    ('In the Ochre study, what fraction of adults met the endpoint?',
     ['In Ochre, 31% of adults met the endpoint.'],
     [('In Ochre, 31% of adults met the endpoint.',[1])],
     ['The Umber study reported that 31% of adults met the endpoint.'], []),
    ('What was the 48-hour relapse risk in the V study?',
     ['The V study reported an 18% relapse risk at 48 hours.'],
     [('The V study reported an 18% relapse risk at 48 hours.',[1])],
     ['At 48 hours, 8% of V study participants had relapsed.'], []),
    ('Which two thresholds for entry were prespecified in Mauve?',
     ['Mauve required both age of at least 65 years and a score strictly above 35.'],
     [('Mauve enrolled participants aged 65 years or older.',[1])],
     ['Mauve required age of at least 65 years and a score above 35.'], []),
    ('Did the two reports agree about the effect of K on signals?',
     ['In Amber, K increased signals relative to placebo.', 'In Beryl, K reduced signals relative to placebo.'],
     [('The two reports disagreed on the direction of the change in signals: K increased signals versus placebo in Amber, but reduced them versus placebo in Beryl.',[1,2])],
     ['In Amber, K raised signals relative to placebo.', 'Beryl found lower signals for K than for placebo.'],[1,2]),
    ('Give the change in count in each of the two trials, Sable and Jade.',
     ['Sable reported a decrease of 8 units.', 'Jade reported a decrease of 5 units.'],
     [('Sable found a decrease of 8 units.',[1]),('Jade reported a decrease of 5 units.',[2])],
     ['The Sable trial observed a decrease of 8 units.', 'Jade recorded a drop of 5 units.'],[1,2]),
    ('What overall inference did Iridium report about B compared with the control?',
     ['In Iridium, B was noninferior to control on safety.', 'Iridium did not establish superiority of B over control for efficacy.'],
     [('Iridium did not establish superior efficacy of B versus control.',[1])],
     ['In Iridium, B passed the noninferiority test versus control on safety, but did not establish superiority to control on efficacy.'],[2]),
    ('What was the estimated duration of response to A in Cedar?',
     ['In Cedar the median duration of response to A was 2 hours.'],
     [('Cedar reported a median response duration for A of 120 minutes.',[1]),
      ('Cedar reported a median response duration for A of 120 minutes.',[1]),
      ('All Cedar participants were older than 80 years.',[1])],
     ['Cedar measured a median response duration of 2 hours with A.'],[1]),
]


def release():
    gold, answers, expected = [], [], {}
    for i,(question, facts, sentences, excerpts, eligible) in enumerate(CASES,1):
        qid = f'fixture{i}'
        conflicts = [dict(id='c1', text='Amber and Beryl disagreed on whether K increased or reduced signals relative to placebo.')] if i==5 else []
        gold.append(dict(qid=qid,question=question,nuggets=[dict(id=f'n{k}',text=text) for k,text in enumerate(facts,1)],conflicts=conflicts))
        answer = dict(metadata=dict(info_need_id=qid,info_need=question,team_id='fixture',submission_id='fixture'),
                      response_str=' '.join(text for text,_ in sentences),
                      sentences=[{f'sentence{k}':dict(text=text,supported_citations=list(map(str,refs)))} for k,(text,refs) in enumerate(sentences,1)],
                      references=[dict(reference_id=str(k), record_id=f'Fictional report {k}',ref_excerpt=text) for k,text in enumerate(excerpts,1)])
        answers.append(answer)
        expected[qid] = dict(covered=['n'+str(x) for x in eligible], events=len(conflicts))
    return answers, gold, expected


def verify(score):
    _, _, expected = release()
    check(len(score['per_question'])==len(expected) and set(expected)=={r['qid'] for r in score['per_question']}, 'case drift')
    bad = {}
    for r in score['per_question']:
        k=r['qid']
        e=expected[k]
        c=r['counts']
        reasons=[]
        if sorted(r['covered_by'])!=e['covered']:
            reasons.append('coverage')
        if c['tp']!=e['events'] or c['fp'] or c['fn']:
            reasons.append('events')
        if k in ('fixture2','fixture3') and not c['unsupported']:
            reasons.append('reference support')
        if k=='fixture4' and c['unsupported']:
            reasons.append('partial answer is supported')
        if k=='fixture8' and (c['duplicates']!=1 or c['unsupported']!=1 or c['matched']!=1 or c['output']!=3):
            reasons.append('precision/duplication')
        if reasons:
            bad[k]=reasons
    return bad


def main():
    os.umask(0o077)
    if sys.argv[1:] == ['prepare']:
        OUT.mkdir(parents=True,exist_ok=False)
        for name,items in zip(('answers','gold'),release()[:2], strict=True):
            (OUT/f'{name}.jsonl').write_bytes(encode(items))
        result=bm.prepare(OUT/'answers.jsonl',OUT/'gold.jsonl',OUT/'arm',judge=TAG)
        check(result['n_requests']==8,'expected eight')
        print('controls phase 1',result['sha256'],result['requests_sha256'])
    elif sys.argv[1:] == ['verify']:
        _, score=bm._verified(OUT/'arm')
        bad=verify(score)
        print('control results',score['sha256'],'failed controls:',bad)
        check(not bad,'calibration not passed')
    else:
        raise SystemExit('use prepare or verify')


if __name__ == '__main__':
    main()
