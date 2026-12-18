function w11(id){
  const {questions}=D.w11;
  const labels={
    A:'W10 combined approach',
    B:'A + primary studies for named trials',
    G:'B + evidence graphs and verified synthesis',
    D:'G + bounded corrective verification',
  };
  const keys=Object.keys(labels);
  const sources=[2,3].map(n=>[n+' papers',questions.filter(q=>q.papers===n)]);
  return pairedStudy(id,'w11',{
    labels,diagnostic:w11Graph,dLabel:'D · With corrections',
    title:'Do evidence graphs and corrections improve coverage?',
    lead:`Four variants answered the same ${questions.length} synthetic questions with four targets each. The primary comparison tests the full set of changes (D) against the W10 approach (A) on these questions.`,
    findings:`${primaryComparison('w11')}
      <h3>Coverage by number of source papers</h3>
      <p class="hint">N counts questions built from two or three papers. Each variant shows credited targets out of all targets in the group. The last column gives the net change from A to D. These comparisons are descriptive.</p>
      ${pairedGroups(keys,'Sources',sources,'w11Sources')}
      ${pairedComparisons('w11',keys,['DA','BA','GB','DG','GA','DB'])}`,
    design:`<p>A runs the combined W10 approach on this cohort.${D.w10?' '+go('w10','Open the earlier W10 study →'):''}</p>
      <p>B can add up to two primary studies from the admitted pool when they match trials named explicitly in the question.</p>
      <p>G builds an evidence graph from one report at a time before the extractor sees the question. It then uses those graphs to synthesize an answer and verify the claims. D adds a limited opportunity to correct claims during verification.</p>`,
  });
}

function w11Graph({graph}){
  if(!graph)return '';
  const {title,identity,lines,edges,claims}=graph;
  const roles=new Map();
  for(const {role,ids} of edges){
    for(const id of ids){
      if(!roles.has(id))roles.set(id,new Set());
      roles.get(id).add(role);
    }
  }
  function excerpts(ids){
    return map(ids,id=>`<div class="paper">
      <div class="tags"><b class="id">${E(id)}</b>${map([...(roles.get(id)||[])],role=>tag(role,'blue'))}</div>
      <p>${E(lines[id])}</p></div>`)||'<p class="hint">No source lines linked.</p>';
  }
  const lineCount=ids=>ids.length+(ids.length===1?' line':' lines');
  const all=Object.keys(lines);
  return `<figure class="card w11Graph">
    <figcaption class="kicker">Evidence graph · one example report</figcaption>
    <h3 class="mt8">${E(title)}</h3>
    <p class="hint mt8">Open a role or a candidate to see its original lines. Matching line IDs connect roles to candidate claims. A candidate can be rejected before the final answer.</p>
    <div class="w11Report">
      <h4>Study identity</h4>
      <p>${E(identity)||'No identity recorded.'}</p>
      ${detail('Original report excerpts · '+lineCount(all),excerpts(all))}
    </div>
    <div class="w11Branch">
      <h4>Evidence roles</h4>
      <div class="w11Roles">${map(edges,({role,ids})=>
        detail(`<span>${E(role)}</span>${tag(lineCount(ids),'blue')}`,excerpts(ids))
      )||'<p class="hint">No roles recorded.</p>'}</div>
    </div>
    <div class="w11Branch">
      <h4>Candidate decisions</h4>
      <div class="w11Claims">${map(claims,({status,text,refs},i)=>
        detail(`<span><span class="id">C${i+1}</span> ${tag(status)} ${tag(lineCount(refs))}<span class="w11Claim">${E(text)}</span></span>`,excerpts(refs))
      )||'<p class="hint">No candidates recorded.</p>'}</div>
    </div>
  </figure>`;
}
