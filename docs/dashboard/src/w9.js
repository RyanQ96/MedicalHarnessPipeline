function w9(id){
  const labels={
    A:'W8 S55 baseline',
    B:'A + study context audit',
    R:'A + primary study promotion before reading',
    C:'R + balanced compression',
    D:'C + study context audit',
  };
  return pairedStudy(id,'w9',{
    labels,groupKeys:['A','D'],diagnostic:w9DraftTrace,
    title:'Which answers covered more targets?',dLabel:'D · Combined',
    lead:`All five variants answered the same ${D.w9.questions.length} new synthetic questions, each with four targets. The primary comparison tests the combined changes in D against the W8 S55 baseline in A.`,
    findings:D.w9.primary?`<div class="card"><h3>Keep the baseline for now</h3>
        <p>The paired sign test gave p = ${E(D.w9.primary.p)} after excluding ties. Leaving out any one question gave a net gain of ${E(D.w9.primary.leave_one_out.join(' to '))} targets. Sentence support decreased. The candidate missed the preset criteria.</p>
        <p>Examples from this run show where gains and losses occurred. In ${go('w9/6','Q6')}, the reading window gained a primary trial. In ${go('w9/3','Q3')}, the Writer reported both reaction rates, but the verification step dropped the sentence. In ${go('w9/11','Q11')}, a paper about a different gene made it into the answer.</p>
        <p class="hint">All 12 questions remain in the comparison. Ten entered the eight-paper route. Two took the unchanged short route. Candidate selection, scope checks and scoring were locked before generation. Future tests need new questions.</p></div>`:'',
    design:`<p>Each variant had the same eight-paper cap, 49,000-token input window and 55% soft target. B and D add the <code>study_context</code> audit.</p>
        <p>W9 kept the W8 writer prompt. For historical context, ${go('workflow/deep-synthesis','open the W6 writer prompt inspector →')}</p>`,
  });
}

function w9DraftTrace(selected){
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
