// W9 is paired by question and target. Never pool these votes with W6 scores.
function w9(id){
  const {questions,prompts=[]}=D.w9;
  const labels={
    A:'W8 S55 baseline',
    B:'A + study context audit',
    R:'A + primary study promotion before reading',
    C:'R + balanced compression',
    D:'C + study context audit',
  };
  const kinds={clinical_named:'Clinical · named',clinical_open:'Clinical · open',basic_open:'Basic · open'};
  const keys=Object.keys(labels);
  const signed=n=>n>0?'+'+n:n<0?'−'+Math.abs(n):'0';
  const coverage=arm=>arm.votes.filter(v=>v===2).length;
  const delta=q=>coverage(q.arms.D)-coverage(q.arms.A);
  const nTargets=sum(questions,q=>q.targets.length);
  const index=questions[Number(id)-1]?Number(id)-1:0;
  const selected=questions[index];
  const summaries=keys.map(key=>{
    const arms=questions.map(q=>q.arms[key]);
    const changes=questions.flatMap(q=>q.arms[key].votes.map((v,i)=>
      Number(v===2)-Number(q.arms.A.votes[i]===2)));
    return {
      key,credited:sum(arms,coverage),split:sum(arms,a=>a.votes.filter(v=>v===1).length),
      gained:changes.filter(v=>v>0).length,lost:changes.filter(v=>v<0).length,
      supported:arms.every(a=>a.supported!=null)?sum(arms,a=>a.supported):null,
      total:arms.every(a=>a.total!=null)?sum(arms,a=>a.total):null,
      tokens:arms.every(a=>a.tokens!=null)?sum(arms,a=>a.tokens):null,
    };
  });
  const baseline=summaries[0],combined=summaries.find(a=>a.key==='D');
  const more=questions.filter(q=>delta(q)>0).length,less=questions.filter(q=>delta(q)<0).length;
  const support=a=>a.total?`${a.supported} / ${a.total} · ${pct(a.supported,a.total)}`:'—';
  const columns=['Arm and change','Credited targets','Gained / lost vs A','Split votes','Qwen support','Tokens'];
  const summary=table(columns,
    summaries.map(a=>[
      `<b class="id">${a.key}</b> &nbsp; ${labels[a.key]}`,
      `<b>${a.credited} / ${nTargets}</b> · ${pct(a.credited,nTargets)}<div class="axis mt8"><i style="width:${pct(a.credited,nTargets)}"></i></div>`,
      a.key==='A'?'—':`${a.gained} / ${a.lost}`,a.split,support(a),a.tokens==null?'—':N(a.tokens),
    ].map((value,i)=>i?`<span class="w9Label" aria-hidden="true">${columns[i]}</span>${value}`:value)),'right w9Results');
  const subgroups=Object.entries(kinds).map(([kind,label])=>{
    const group=questions.filter(q=>q.kind===kind);
    const targets=sum(group,q=>q.targets.length);
    const total=key=>sum(group,q=>coverage(q.arms[key]))+' / '+targets;
    return [label,group.length,total('A'),total('D'),signed(sum(group,delta))];
  });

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
    return `<details class="w9Answer" data-arm="${key}" ${key==='A'||key==='D'?'open':''}>
      <summary><span class="id">${key}</span><span>${labels[key]}</span>${tag(coverage(arm)+' / '+selected.targets.length,'on')}</summary>
      <div class="inside"><div class="hint">Qwen support &nbsp; ${support(arm)}${arm.tokens==null?'':' &nbsp; · &nbsp; '+N(arm.tokens)+' tokens'}</div>
      <div class="sentences">${sentences||'<p>No answer sentences.</p>'}</div></div></details>`;
  }

  function draftTrace(){
    const record=selected.diagnostic;
    if(!record)return '';
    if(!record.drafts.length)return '<p class="hint">This question used the original short route. All arms shared the answer.</p>';
    const changes=map(record.promoted,p=>`<p>PMID ${E(p.pmid)} · ${E(p.title)}</p>`);
    const draft=map(record.drafts,d=>{
      const signs=d.flags.length?`<p class="hint">Flags across verification attempts · ${E(d.flags.join(' · '))}</p>`:'';
      const edit=d.revision&&d.revision!==d.text?`<p><b>Revised wording</b> ${E(d.revision)}</p>`:'';
      const citations=map(Object.entries(d.sources),([k,v])=>`<div class="paper"><b>${E(k)}</b><p>${E(v)}</p></div>`);
      return detail(`<span class="id">${E(d.id)}</span><span>${E(d.text)} ${tag(d.action)} ${tag(d.selected?'selected':'dropped',d.selected?'on':'warn')}</span>`,
        signs+edit+citations);
    });
    return detail('D · Inspect paper replacements and the Writer draft',`
      <h4>Papers added to the reading window</h4>${changes||'<p>No substitutions.</p>'}
      <h4>Draft before claim checks</h4>
      <p class="hint">These are unverified proposals. Expand any sentence to see the original citations, flags and edits. Selection records reconciliation before the last context audit. Reviewers only scored the final answers below.</p>
      <div class="w9Draft">${draft}</div>`);
  }

  function target(text,i){
    const a=selected.arms.A.votes[i]===2,d=selected.arms.D.votes[i]===2;
    return `<div class="w9Target"><div><b class="id">T${i+1}</b> &nbsp; ${E(text)}
      ${a===d?'':tag(d?'D gained':'D lost',d?'on':'warn')}</div>
      <div class="tags">${map(keys,k=>{
        const v=selected.arms[k].votes[i];
        return tag(k+' · '+v,v===2?'on':v===1?'warn':'');
      })}</div></div>`;
  }

  return intro('W9 / Paired experiment','Which answers covered more targets?',
    `All five variants answered the same ${questions.length} new synthetic questions, each with four targets. The primary comparison tests the combined changes in D against the W8 S55 baseline in A.`)+`
    ${band([
      [`${baseline.credited} <small>/ ${nTargets}</small>`,'A · Baseline','Targets both readers credited'],
      [`${combined.credited} <small>/ ${nTargets}</small>`,'D · Combined','Targets both readers credited'],
      [signed(combined.credited-baseline.credited),'Net targets · D vs A',`${combined.gained} gained · ${combined.lost} lost`],
      [`${more} <small>/ ${questions.length}</small>`,'Questions favoring D',`${questions.length-more-less} tied · ${less} favored A`],
    ])}
    <section class="stack">
      ${heading('Compare all five variants','Two blinded AI readers judged each target using the answer and its citations. Both had to agree it was covered. Evidence from any cited source could count. A split means only one reader gave credit.')}
      ${summary}
      ${D.w9.primary?`<div class="card"><h3>Keep the baseline for now</h3>
        <p>The paired sign test gave p = ${D.w9.primary.p} after excluding ties. Leaving out any one question gave a net gain of ${D.w9.primary.leave_one_out.join(' to ')} targets. Sentence support decreased. The candidate missed the preset criteria.</p>
        <p>Examples from this run show where gains and losses occurred. In ${go('w9/6','Q6')}, the reading window gained a primary trial. In ${go('w9/3','Q3')}, the Writer reported both reaction rates, but the verification step dropped the sentence. In ${go('w9/11','Q11')}, a paper about a different gene made it into the answer.</p>
        <p class="hint">All 12 questions remain in the comparison. Ten entered the eight-paper route. Two took the unchanged short route. Candidate selection, scope checks and scoring were locked before generation. Future tests need new questions.</p></div>`:''}
      <p class="hint">Qwen checked sentences against their citations without seeing the reference targets. Its support rate pools sentences across questions. Token totals include generation prompts and completions. A dash means unavailable or inapplicable.</p>
      <p class="hint">This small synthetic set cannot establish performance on hidden NIH questions. The AI readers may share errors. W6 used different questions and scoring.</p>
      ${detail('Question groups, study design and prompts',`
        ${table(['Question type','Questions','A targets','D targets','Net targets'],subgroups,'right')}
        <p>Each variant had the same eight-paper cap, 49,000-token input window and 55% soft target. B and D add the <code>study_context</code> audit.</p>
        <p>W9 kept the W8 writer prompt. For historical context, ${go('workflow/deep-synthesis','open the W6 writer prompt inspector →')}</p>
        ${map(prompts,p=>detail(E(p.name),copyblock(p.text)))}`)}
    </section>
    <section>
      <div class="controls" id="inspector"><h2>Inspect a question</h2>${go('w9','↑ Study summary')}</div>
      <div class="layout">
        <aside class="rail w9Rail" aria-label="W9 questions"><div class="railtitle">Targets · A → D</div>
          ${map(questions,(q,i)=>`<a href="#w9/${i+1}" ${i===index?'class="sel" aria-current="true"':''}>
            <span class="rn">Q${i+1}</span><span class="w9Short">${E(q.question)}</span>
            <span class="id">${coverage(q.arms.A)} → ${coverage(q.arms.D)}</span></a>`)}
        </aside>
        <article id="w9Question" class="stack">
          <div class="pane">
            <div class="actionrow mb"><div class="tags">${tag('Q'+(index+1)+' · '+selected.id,'on')}${tag(kinds[selected.kind])}</div>
              ${tag('D vs A · '+signed(delta(selected))+(Math.abs(delta(selected))===1?' target':' targets'))}</div>
            <h3 class="question">${E(selected.question)}</h3>
            <p class="hint mt">Each number shows how many readers credited this target. A score of 2 counts toward coverage.</p>
            ${map(selected.targets,target)}
          </div>
          ${draftTrace()}
          <h3>Answers and cited evidence</h3>
          <p class="hint">Expand an answer, then select a sentence to read its cited excerpts. Reference numbers belong to that answer.</p>
          <div class="pair w9Pair">${answer('A')}${answer('D')}</div>
          <div>${map(['B','R','C'],answer)}</div>
          <div class="navpair">${index?go('w9/'+index,'← Q'+index):'<span></span>'}
            ${index+1<questions.length?go('w9/'+(index+2),'Q'+(index+2)+' →'):go('w9','↑ Study summary')}</div>
        </article>
      </div>
    </section>`;
}
