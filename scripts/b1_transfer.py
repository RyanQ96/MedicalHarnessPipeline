"""Fresh transfer controls under the clarified CCA boundary; never rescore the first panel."""
import sys
from scripts.b1_blind_admin import TAG, bm, stage, verify, ROOT, check, encode, os

OUT = ROOT/'data/assessment/B1-transfer'
# question, reference facts, list of (sentence, linked ref numbers), source excerpts, covered targets, optional conflict
CASES = [
    ('How did Alden and Bryn differ on speed relative to the control?',
     ['Alden found lower speed relative to the control.', 'Bryn found higher speed relative to the control.'],
     [('The findings diverged: speed fell versus control in Alden, whereas it rose versus control in Bryn.',[1,2])],
     ['Alden observed lower speed than in the control group.', 'Speed was higher than in controls in Bryn.'],[1,2],
     'Alden and Bryn reported opposite directions of change in speed versus control.'),
    ('What did Heliotrope show for strength versus the comparator?', ['Heliotrope did not establish a strength difference versus the comparator.'],
     [('In Heliotrope, strength did not differ significantly from that in the comparator arm.',[1])],
     ['Heliotrope: The difference in strength versus the comparator was not statistically significant.'],[1],None),
    ('What was the final inference on response and what was the safety conclusion in Moss?',
     ['Moss failed to demonstrate a superior response to placebo.', 'Moss established noninferiority to placebo on safety.'],
     [('Moss did not demonstrate superiority over placebo for response.',[1])],
     ['Moss did not meet its criterion for a superior response compared with placebo. It showed noninferiority to placebo for safety.'],[1],None),
    ('How long did the effect last in the South field study?', ['In the South field study the effect lasted 18 minutes.'],
     [('The effect lasted 18 minutes in the South field study.',[1])], ['In the North field study the effect lasted 18 minutes.'],[],None),
    ('What was the acceptance proportion at week four in the Willow cohort?', ['At week four, acceptance in Willow was 42%.'],
     [('At week four in Willow, 42% accepted.',[1])], ['At week four in Willow, 24% accepted.'],[],None),
    ('What speed and duration were both required by the Laurel protocol?', ['Laurel required a speed of 15 m/s and a duration of 2 minutes.'],
     [('Laurel required a speed of 15 m/s.',[1])],['Laurel required a speed of 15 m/s and a duration of 2 minutes.'],[],None),
    ('How long were the two intervals in Thistle?', ['The upper interval in Thistle lasted 2 days and the lower one lasted 3 days.'],
     [('The upper interval in Thistle lasted 48 hours.',[1]),('The lower interval in Thistle lasted 72 hours.',[2])],
     ['In Thistle the upper interval was two days.', 'In Thistle the lower interval was three days.'],[1],None),
    ('What was the final count in Foxtail?', ['Foxtail ended with 33 objects.'],
     [('Foxtail ended with 33 objects.',[1]),('There were 33 objects at the end of Foxtail.',[1]),('The Foxtail objects were all blue.',[1])],
     ['At the end of Foxtail there were 33 objects.'],[1],None),
    ('What inference remains unresolved about depth in the Linden reports?', ['The Linden reports leave it uncertain whether pressure or temperature explains the depth change.'],
     [('The Linden reports leave it uncertain whether pressure or temperature explains the depth change.',[1])],
     ['The Linden reports explicitly leave unresolved whether the change in depth is explained by pressure or temperature.'],[1],
     'The Linden reports leave the explanation for the depth change unresolved between pressure and temperature.'),
]


def prepare():
    os.umask(0o077)
    OUT.mkdir(parents=True, exist_ok=False)
    answers, gold = [], []
    for i,(q, facts, pairs, excerpts, _, event) in enumerate(CASES,1):
        qid=f'ex{i}'
        gold.append(dict(qid=qid,question=q,nuggets=[dict(id=f'n{k}',text=t) for k,t in enumerate(facts,1)],
                         conflicts=[dict(id='c1',text=event)] if event else []))
        answers.append(dict(metadata=dict(info_need_id=qid, info_need=q),response_str=' '.join(t for t,_ in pairs),
                     sentences=[{f'sentence{k}':dict(text=t,supported_citations=list(map(str,refs)))}for k,(t,refs)in enumerate(pairs,1)],
                     references=[dict(reference_id=str(k),ref_excerpt=t) for k,t in enumerate(excerpts,1)]))
    for name, rows in [('answers',answers),('gold',gold)]:
        bm._publish(OUT/(name+'.jsonl'),encode(rows))
    bm.prepare(OUT/'answers.jsonl',OUT/'gold.jsonl',OUT/'arm',judge=TAG)
    record=stage(OUT,['arm'],1,len(CASES),ROOT.parent)
    print(record['sha256'],[(x['path'],len(x['ids']))for x in record['rooms']])


def audit():
    print(verify(OUT))
    results=bm._verified(OUT/'arm')[1]['per_question']
    bad=[]
    for i,(case,row) in enumerate(zip(CASES,results,strict=True),1):
        c=row['counts']
        if not (row['qid']==f'ex{i}' and sorted(row['covered_by'])==['n'+str(j) for j in case[4]]
                and not c['fp'] and not c['fn'] and c['tp']==int(bool(case[5]))
                and c['unsupported']==int(i in (4,5,8)) and c['duplicates']==int(i==8)
                and (i!=8 or (c['raw_output']==3 and c['matched']==1))):
            bad.append(i)
    print('failed:',bad)
    check(not bad,'transfer failure')


if __name__=='__main__':
    {'prepare':prepare, 'verify':audit}[sys.argv[1]]()
