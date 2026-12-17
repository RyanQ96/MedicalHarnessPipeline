() => {
  const one = s => document.querySelector(s), all = s => [...document.querySelectorAll(s)];
  const data = JSON.parse(one('#data').textContent);
  const result = {width:innerWidth, pages:0, candidateChecks:0, errors:[]};
  let step = '';
  function test(a,label){if(!a && result.errors.length<24)result.errors.push([step,label])}
  function go(path){const a=document.createElement('a');a.href='#'+path;document.body.appendChild(a);a.click();a.remove()}
  function choose(selector, value){const el=one(selector);el.value=value;el.dispatchEvent(new Event('change',{bubbles:true}))}
  try {
    go('workflow');one('#architecture a[href="#workflow/run/6-plan"]').click();
    test(one('#runQuestion').value==='6','Q6 is the default');
    test(one('#runPanel').textContent.includes('menopausal hormone therapy'),'real search plan');
    const keys=all('#runStep option').map(o=>o.value);
    test(keys.length===29,'step count');
    for(let i=1;i<=6;i++){
      const q=data.qs[i-1],x=q.execution;
      choose('#runQuestion',i);
      for(const k of keys){
        step=i+'-'+k;
        choose('#runStep',k);
        const pane=one('#runPanel');
        test(pane.dataset.stepId===k,'wrong active step');
        test(document.documentElement.scrollWidth<=innerWidth+2,'page overflow');
        test(!/\bundefined\b|\bNaN\b/.test(pane.innerText),'undisplayed value');
        test(pane.querySelector('.rbody').innerText.trim().length>12,'no output');
        test(one('#runQuestion').value===String(i),'question changed');
        test(all('#runRail a').length===keys.length,'rail incomplete');
        test(Math.abs([...one('.runmeta tbody').rows].slice(0,-1).reduce((a,tr)=>a+(parseFloat(tr.cells[5].textContent)||0),0)-data.versions.w6.score[i-1].seconds)<.006,'time mismatch');
        if(k==='rank1'||k==='rank2'){
          const id=x.events[x.groups[k==='rank1'?'initial':'hybrid'][0]].rerank.keys[0];
          one('#rmore').click();test(one('#rpage').textContent.startsWith('11'),'ranking pagination');
          const s=one('#rfind');s.value=id;s.dispatchEvent(new Event('input',{bubbles:true}));
          test(one('#rrows').textContent.includes(id),'ranking ID search');
        }
        if(k==='claim_decision'){
          for(const [id,row] of Object.entries(q.candidates)){
            choose('#runClaim',id);result.candidateChecks++;
            test(one('#claimPath').textContent.includes(row.text),'wrong claim '+id);
            if(row.final) test(one('#claimPath').textContent.includes('Selected as S'+row.final),'final mapping '+id);
          }
        }
        if(k==='window')test(pane.querySelector('.rbody').textContent.includes(q.execution.events[q.execution.groups.window[0]].spans[0]),'window text');
        if(k==='focus_write')test(pane.querySelector('.rbody').textContent.includes(q.packet.user),'writer request');
        if(k==='export')test(pane.querySelector('.rbody').textContent.includes(data.answers.w6[q.qid].text),'wrong export');
        if(k==='judge')test(pane.textContent.includes(`${q.counts.covered} / ${q.counts.reference}`),'coverage mismatch');
        result.pages++;
      }
    }
    go('workflow/run/6-readback');
    choose('#runClaim','A2');
    test(one('#claimPath').textContent.includes('specific CEE-MPA subgroup'),'locator explanation missing');
    test(one('#claimPath').textContent.includes('Selected as S1'),'A2 transcript');
    one('#runPanel a[href="#workflow/readback"]').click();test(one('#modContent').innerText.includes('Look again'),'module link');
    go('workflow/run/6-plan');
  } catch(err){result.errors.push([step,err.message,err.stack.slice(0,300)])}
  return result;
}
