// A paired study keeps its questions, votes and assessment separate from other runs.
const signedChange=n=>n>0?'+'+n:n<0?'−'+Math.abs(n):'0';
const targetCredit=arm=>arm.votes.filter(v=>v===2).length;

function pairedChange(questions,key,base){
  let gained=0,lost=0,more=0,less=0;
  for(const {arms} of questions){
    const delta=targetCredit(arms[key])-targetCredit(arms[base]);
    if(delta>0)more++;
    if(delta<0)less++;
    arms[key].votes.forEach((v,i)=>{
      const before=arms[base].votes[i]===2;
      if(v===2&&!before)gained++;
      if(v!==2&&before)lost++;
    });
  }
  return {gained,lost,more,less,tied:questions.length-more-less};
}

function pairedGroups(keys,title,groups,cls){
  const rows=groups.map(([label,group])=>{
    const targets=sum(group,q=>q.targets.length);
    const total=key=>sum(group,q=>targetCredit(q.arms[key]));
    return [label,group.length,...keys.map(k=>total(k)+' / '+targets),signedChange(total('D')-total('A'))];
  });
  return table([title,'N',...keys,'D − A'],rows,'right studyMini '+cls);
}

function primaryComparison(page){
  const {primary,notes=[]}=D[page];
  return `<div class="card studyNotes ${page}Notes">
      <h3>Primary comparison · D vs A</h3>
      <p>The paired sign test excluded tied questions and gave p = ${E(primary.p)}. Leaving out one question at a time put the net change in credited targets between ${primary.leave_one_out.map(signedChange).join(' and ')}.</p>
      ${notes.length?`<ul>${map(notes,n=>`<li>${E(n)}</li>`)}</ul>`:''}
    </div>`;
}

function pairedComparisons(page,keys,pairs){
  const {questions}=D[page],sources=questions[0].papers!=null;
  const comparisons=table(['Pair','Net targets','Gained / lost','More / tied / fewer'],
    pairs.map(([a,b])=>{
      const {gained,lost,more,tied,less}=pairedChange(questions,a,b);
      return [a+' vs '+b,signedChange(gained-lost),gained+' / '+lost,more+' / '+tied+' / '+less];
    }),`right studyPairs studyMini ${page}Pairs`);
  const byQuestion=table(['Question',...(sources?['Papers']:[]),...keys,'D − A'],questions.map(({arms,papers},i)=>[
    go(page+'/'+(i+1),'Q'+(i+1)),...(sources?[E(papers)]:[]),...keys.map(k=>targetCredit(arms[k])),
    signedChange(targetCredit(arms.D)-targetCredit(arms.A)),
  ]),`right studyMini ${page}Coverage`);
  return detail('Paired comparisons and coverage by question',`
    <p>Each row compares the first variant with the second on the same targets. The last column counts questions where the first variant covered more, the same number or fewer. Secondary comparisons are descriptive.</p>
    ${comparisons}
    <h4>Credited targets out of four</h4>
    ${byQuestion}`);
}

function pairedStudy(id,page,{
  labels,title,lead,dLabel,findings,design,groupKeys=Object.keys(labels),diagnostic,
}){
  const {questions,prompts=[]}=D[page],version=page.toUpperCase();
  const kinds={clinical_named:'Clinical · named',clinical_open:'Clinical · open',basic_open:'Basic · open'};
  const keys=Object.keys(labels);
  const delta=q=>targetCredit(q.arms.D)-targetCredit(q.arms.A);
  const nTargets=sum(questions,q=>q.targets.length);
  const index=questions[Number(id)-1]?Number(id)-1:0;
  const selected=questions[index];
  const summaries=keys.map(key=>{
    const arms=questions.map(q=>q.arms[key]);
    return {
      key,credited:sum(arms,targetCredit),split:sum(arms,a=>a.votes.filter(v=>v===1).length),
      ...pairedChange(questions,key,'A'),
      supported:arms.every(a=>a.supported!=null)?sum(arms,a=>a.supported):null,
      total:arms.every(a=>a.total!=null)?sum(arms,a=>a.total):null,
      tokens:arms.every(a=>a.tokens!=null)?sum(arms,a=>a.tokens):null,
    };
  });
  const baseline=summaries.find(a=>a.key==='A'),combined=summaries.find(a=>a.key==='D');
  const {more,tied,less}=combined;
  const support=a=>a.total?`${a.supported} / ${a.total} · ${pct(a.supported,a.total)}`:'—';
  const columns=['Arm and change','Credited targets','Gained / lost vs A','Split votes','Qwen support','Tokens'];
  const summary=table(columns,
    summaries.map(a=>[
      `<b class="id">${a.key}</b> &nbsp; ${labels[a.key]}`,
      `<b>${a.credited} / ${nTargets}</b> · ${pct(a.credited,nTargets)}<div class="axis mt8"><i style="width:${pct(a.credited,nTargets)}"></i></div>`,
      a.key==='A'?'—':`${a.gained} / ${a.lost}`,a.split,support(a),a.tokens==null?'—':N(a.tokens),
    ].map((value,i)=>i?`<span class="studyLabel" aria-hidden="true">${columns[i]}</span>${value}`:value)),`right studyResults ${page}Results`);
  const subgroups=Object.entries(kinds).map(([kind,label])=>[label,questions.filter(q=>q.kind===kind)]);

  function answer(key){
    const arm=selected.arms[key];
    const sentences=map(arm.answer,(sentence,i)=>{
      const cites=map(sentence.refs,n=>`<span class="citation">[${E(n)}]</span> `);
      const papers=map(sentence.refs,n=>{
        const ref=arm.refs[n],title=ref.title||'Cited paper';
        const link=/^https?:\/\//i.test(ref.url)?ext(ref.url,title):E(title);
        return `<div class="paper"><b>[${E(n)}] ${link}</b><p>${E(ref.excerpt)}</p></div>`;
      });
      return detail(`<span class="id">S${i+1}</span><span>${E(sentence.text)} ${cites}</span>`,papers||'No cited excerpt.');
    });
    return `<details class="studyAnswer ${page}Answer" data-arm="${key}" ${key==='A'||key==='D'?'open':''}>
      <summary><span class="id">${key}</span><span>${labels[key]}</span>${tag(targetCredit(arm)+' / '+selected.targets.length,'on')}</summary>
      <div class="inside"><div class="hint">Qwen support &nbsp; ${support(arm)}${arm.tokens==null?'':' &nbsp; · &nbsp; '+N(arm.tokens)+' tokens'}</div>
      <div class="sentences">${sentences||'<p>No answer sentences.</p>'}</div></div></details>`;
  }

  function target(text,i){
    const a=selected.arms.A.votes[i]===2,d=selected.arms.D.votes[i]===2;
    return `<div class="studyTarget ${page}Target"><div><b class="id">T${i+1}</b> &nbsp; ${E(text)}
      ${a===d?'':tag(d?'D gained':'D lost',d?'on':'warn')}</div>
      <div class="tags">${map(keys,k=>{
        const v=selected.arms[k].votes[i];
        return tag(k+' · '+v,v===2?'on':v===1?'warn':'');
      })}</div></div>`;
  }

  return intro(version+' / Paired experiment',title,lead)+`
    ${band([
      [`${baseline.credited} <small>/ ${nTargets}</small>`,'A · Baseline','Targets both readers credited'],
      [`${combined.credited} <small>/ ${nTargets}</small>`,dLabel,'Targets both readers credited'],
      [signedChange(combined.credited-baseline.credited),'Net targets · D vs A',`${combined.gained} gained · ${combined.lost} lost`],
      [`${more} <small>/ ${questions.length}</small>`,'Questions favoring D',`${tied} tied · ${less} favored A`],
    ])}
    <section class="stack studyOverview">
      ${heading('Compare all variants','Two blinded AI readers judged each target using the answer and its citations. Both had to agree it was covered. Evidence from any cited source could count. A split means only one reader gave credit.')}
      ${summary}
      ${findings}
      <p class="hint">Qwen checked sentences against their citations without seeing the reference targets. Its support rate pools sentences across questions. Token totals include generation prompts and completions. A dash means unavailable or inapplicable.</p>
      <p class="hint">This small synthetic set cannot establish performance on hidden NIH questions. The AI readers may share errors. W6 used different questions and scoring.</p>
      ${detail('Question groups, study design and prompts',`
        <p>N counts questions in each group. Each variant shows credited targets out of all targets in the group. The final column shows the net change from A to D.</p>
        ${pairedGroups(groupKeys,'Question type',subgroups,'studyGroups')}
        ${design}
        ${map(prompts,p=>detail(E(p.name),copyblock(p.text)))}`)}
    </section>
    <section>
      <div class="controls" id="inspector"><h2>Inspect a question</h2>${go(page,'↑ Study summary')}</div>
      <div class="layout">
        <aside class="rail studyRail ${page}Rail" aria-label="${version} questions"><div class="railtitle">Targets · A → D</div>
          ${map(questions,(q,i)=>`<a href="#${page}/${i+1}" ${i===index?'class="sel" aria-current="true"':''}>
            <span class="rn">Q${i+1}</span><span class="studyShort">${E(q.question)}</span>
            <span class="id">${targetCredit(q.arms.A)} → ${targetCredit(q.arms.D)}</span></a>`)}
        </aside>
        <article id="${page}Question" class="stack studyQuestion stickytitle">
          <div class="pane">
            <div class="actionrow mb"><div class="tags">${tag('Q'+(index+1)+' · '+selected.id,'on')}${tag(kinds[selected.kind])}
              ${selected.papers==null?'':tag(selected.papers+' source papers')}</div>
              ${tag('D vs A · '+signedChange(delta(selected))+(Math.abs(delta(selected))===1?' target':' targets'))}</div>
            <h3 class="question">${E(selected.question)}</h3>
            <p class="hint mt">Each number shows how many readers credited this target. A score of 2 counts toward coverage.</p>
            ${map(selected.targets,target)}
          </div>
          ${diagnostic?diagnostic(selected):''}
          <h3>Answers and cited evidence</h3>
          <p class="hint">Expand an answer, then select a sentence to read its cited excerpts. Reference numbers belong to that answer.</p>
          <div class="pair studyPair">${answer('A')}${answer('D')}</div>
          <div>${map(keys.filter(key=>key!=='A'&&key!=='D'),answer)}</div>
          <div class="navpair">${index?go(page+'/'+index,'← Q'+index):'<span></span>'}
            ${index+1<questions.length?go(page+'/'+(index+2),'Q'+(index+2)+' →'):go(page,'↑ Study summary')}</div>
        </article>
      </div>
    </section>`;
}
