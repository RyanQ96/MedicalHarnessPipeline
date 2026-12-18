function w10(id){
  const {questions,primary,notes=[]}=D.w10;
  const {probes=[],replay}=D.w10;
  function diagnostic(q){
    const provenance=q.origins?detail('D · Where did each sentence come from?',
      map(q.origins,(name,i)=>`<p><b>S${i+1} · ${E(name)}</b> ${E(q.arms.D.answer[i].text)}</p>`)):'';
    const matching=probes.filter(p=>p.qid===q.id);
    if(!matching.length)return provenance;
    const analysis=map(matching,p=>{
      const arms=Object.entries(p.probes).map(([k,v])=>detail(E(k+' · '+v.question),
        map(v.texts,t=>`<p>${E(t)}</p>`))).join('');
      const excerpts=Object.values(p.lines).map(t=>`<p>${E(t)}</p>`).join('');
      return `<h4>${E(p.explicit)} · PMID ${E(p.key)}</h4>
        ${detail('Original input report · '+p.source_count+' lines',excerpts)}
        ${detail('Recorded proposals before checks',map(p.recorded,t=>`<p>${E(t)}</p>`))}${arms}`;
    });
    return provenance+detail('Exploratory study name order test',`
      <p>These raw proposals can contain incorrect trial labels and outcomes. The model saw the same report with three question variants. Each report was read separately. This diagnostic did not change any scores.</p>
      <p>The BELINDA record names NCT03570892. The original question led the reader to call this ZUMA-7. Reversing or omitting the names corrected the label on this report. One example cannot establish a general order effect.</p>
      ${analysis}`);
  }
  const labels={
    A:'W8 S55 baseline',
    W:'W9 combined changes',
    B:'A + rereading, checking study identity and merging findings',
    D:'B with paper swaps based on relevance',
  };
  const pairs=[['D','A'],['B','A'],['D','B'],['W','A'],['D','W']];
  const comparisons=table(['Pair','Net targets','Gained / lost','More / tied / fewer'],
    pairs.map(([a,b])=>{
      const {gained,lost,more,tied,less}=pairedChange(questions,a,b);
      return [a+' vs '+b,signedChange(gained-lost),gained+' / '+lost,more+' / '+tied+' / '+less];
    }),'right w10Pairs studyMini');
  const keys=Object.keys(labels);
  const byQuestion=table(['Question',...keys,'D − A'],questions.map(({arms},i)=>[
    go('w10/'+(i+1),'Q'+(i+1)),...keys.map(k=>targetCredit(arms[k])),
    signedChange(targetCredit(arms.D)-targetCredit(arms.A)),
  ]),'right w10Coverage studyMini');
  return pairedStudy(id,'w10',{
    labels,diagnostic,title:'Does rereading individual reports improve coverage?',dLabel:'D · Rereading',
    lead:`Four variants answered ${questions.length} synthetic questions with four targets each. The primary test compares the W8 S55 baseline (A) with rereading individual reports and replacing up to two papers in an eight-paper window (D).`,
    findings:`<div class="card w10Notes">
      <h3>Primary comparison · D vs A</h3>
      <p>The paired sign test excluded tied questions and gave p = ${E(primary.p)}. Leaving out one question at a time put the net change in credited targets between ${primary.leave_one_out.map(signedChange).join(' and ')}.</p>
      ${notes.length?`<ul>${map(notes,n=>`<li>${E(n)}</li>`)}</ul>`:''}
    </div>
    ${probes.length?`<p>${go('w10/3','Inspect the study name order test in Q3 →')}</p>`:''}
    ${replay?detail('Development replay · the previous 12 W9 questions',`
      <p>These questions had already informed development. Reusing the original A and W answers, we ran B and D on the saved baseline traces and obtained two fresh anonymous reads of all four arms. Scores below can differ from the historical review. They are excluded from the primary comparison above.</p>
      ${table(['Arm','Targets','Full support','Tokens'],keys.map(k=>[k,replay[k].hits+' / 48',replay[k].supported+' / '+replay[k].sentences,N(replay[k].tokens)]),'right studyMini')}`):''}
    ${detail('Paired comparisons and coverage by question',`
      <p>Each row compares the first variant with the second on the same targets. The last column counts questions where the first variant covered more, the same number or fewer. Secondary comparisons are descriptive.</p>
      ${comparisons}
      <h4>Credited targets out of four</h4>
      ${byQuestion}`)}`,
    design:`<p>W uses the W9 combined approach on these W10 questions.${D.w9?' '+go('w9','Open the earlier W9 study →'):''}</p>
      <p>B rereads one report at a time, checks which study each finding belongs to and merges the findings into the answer. D can replace up to two papers in B’s rereading window based on relevance. Both variants keep the same eight-paper cap for this extra pass.</p>`,
  });
}
