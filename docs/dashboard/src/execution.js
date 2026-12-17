function renderExecution(arg){
  const [sample,step]=String(arg||'6-plan').split('-');
  const n=/^[1-6]$/.test(sample)?Number(sample):6, q=qs[n-1], x=q.execution;
  const pos=Math.max(0,runSteps.findIndex(s=>s[0]===step));
  const [k,name,moduleId,description]=runSteps[pos];
  const r=score('w6',n), module=wf.find(z=>z.id===moduleId);
  const infos=runSteps.map(z=>stepInfo(q,z[0])),info=infos[pos], u=info.s;
  runContext={q,k,n,pos};runList=null;
  const stepLink=(i,label,cls='link')=>runLink(n,runSteps[i][0],label,cls);
  const previous=pos===0?go('workflow','← Diagram','btn compact'):stepLink(pos-1,'← Previous','btn compact');
  const next=pos===runSteps.length-1?go('audit/'+q.facts[0].id,'Open fact audit →','btn pri compact'):stepLink(pos+1,'Next step →','btn pri compact');
  const raw=k==='judge'?{...x.judge,counts:q.counts,claims:q.claims}:
    k==='export'?{audit_issues:r.audit_issues,verbatim_issues:x.issues}:
    info.idx.map((i,j)=>({log_index:i,...info.rows[j]}));
  const summary=map(runSteps,([key,title],i)=>{
    const v=infos[i],s=v.s,headline=v.stats[0];
    return `${runSections[key]?`<div class="railtitle">${runSections[key]}</div>`:''}${stepLink(i,`<span class="rnum">${sequenceNumber(i+1)}</span><span><b>${E(title)}</b><small>${s.sec===null&&key!=='export'?'Not called':E(headline[0])+' '+E(headline[1].toLowerCase())} · ${duration(s.sec)}</small></span>`,i===pos?'sel':'')}`;
  });
  const timing=k==='judge'?'Offline only. Recorded judge requests are not part of generation totals. No per-subtask timer is available.':
    k==='export'?'The archive did not record a separate export timer.':
    k==='initial'||k==='hybrid'?'Time is the logged retrieval duration minus its nested reranking timer. BM25, dense search and fusion are not separately timed.':
    ['rank1','rank2'].includes(k)?'The recorded reranking timer is part of retrieval. Here it is shown separately and counted once.':
    u.sec===null?'No event recorded for this stage.':u.sec===0?'The archive reports zero at timer precision. This does not establish zero compute.':
    'Sum of logged event durations. Parallel checks can overlap. This is not wall-clock latency.';
  const rawToggle=detail(k==='judge'?'Judge records, costs and claim checks':k==='export'?'Verbatim audit status':`Source events · ${info.rows.length} records`,
    (info.e.rerank?'<p>The original retrieval event includes its nested reranker. The two display steps reference the same record.</p>':'')+copyblock(JSON.stringify(raw,null,2)));
  const ledger=table(['Component','Output','Calls','In','Out','Time'],runSteps.map((s,i)=>{
      const v=infos[i],z=v.s;return [stepLink(i,sequenceNumber(i+1)+' · '+s[1]),z.sec===null&&s[0]!=='export'?'Not called':E(v.stats[0].join(' ')),z.calls||'–',z.calls?N(z.input):'–',z.calls?N(z.output):'–',duration(z.sec)];
    }),'right');
  const sameQ = D.versions.w6.score.find(v=>v.q===q.qid);
  const quick = [['plan','Plan'],['initial','Search'],['rank1','Rerank'],['draft','Draft'],['hybrid','Dense'],['focus_core','Core papers'],['focus_write','Writer'],['claim_decision','Decisions'],['judge','Score']];
  return `<div class="runhead"><div class="actionrow"><div class="kicker eyeline">Workflow / W6 full run</div>${go('workflow','← Architecture & prompts','link')}</div>
    <div class="actionrow"><h1>Follow one question.</h1><select aria-label="Select a saved question" id="runQuestion">${opts(topics.map((s,i)=>[i+1,`Q${i+1} · ${s}`]),n)}</select></div>
    <p class="runquestion">${E(q.question)}</p><div class="tags">${tag('Saved run · no live inference','on')}${tag(q.run.route+' route')}${tag(x.events.length+' generation events')}${tag('W6 · saved W4 plan')}</div></div>
    <div class="runmetrics">${map([[N(x.events[x.groups.focus[0]].total_docs),'Unique papers'],[q.n_drafts,'Draft candidates'],[q.n_valid,'Passed verification'],[q.selected.length,'Final sentences'],[r.covered+'/'+r.reference,'Local v2 coverage'],[N(sameQ.prompt_tokens+sameQ.completion_tokens),'Generation tokens']],([v,s])=>`<div><b>${v}</b><small>${s}</small></div>`)}</div>
    <div class="runmeta">${detail('All component metrics · '+r.llm_calls+' generation calls · '+r.seconds+' s summed',`<p>Logged generation calls: ${N(r.prompt_tokens)} input + ${N(r.completion_tokens)} output tokens. Component durations sum to ${r.seconds} s before rounding. Parallel events overlap: do not treat this as elapsed time. Calls count logged chat usage, not encoder batches. The export timer was not recorded. The judge is offline and excluded from generation costs.</p>${ledger}<p>The two retrieval records each include reranking; the table subtracts the inner timer before showing the search row. Lookup and support events are grouped by function within each pass. The original log index is available on each step. No separate timings are invented for unmetered operations.</p><p class="file">data/w6/release/end_to_end/traces/${q.qid}.json<br>SHA-256 ${x.hashes.trace}<br>judge_v2/${q.qid}.json<br>SHA-256 ${x.hashes.judge}</p>`)}</div>
    <div id="runDock"><div class="rquick">${map(quick,([key,label])=>runLink(n,key,label,'chip'+(k===key?' on':'')))}</div>
    <div class="runselect"><select aria-label="Choose a component" id="runStep">${opts(runSteps.map(([key,t],j)=>[key,sequenceNumber(j+1)+' · '+t]),k)}</select></div></div>
    <div class="layout runlayout"><aside id="runRail" class="rail" aria-label="All run steps">${summary}</aside>
    <article class="pane rview" id="runPanel" data-step-id="${k}"><div class="actionrow"><span class="kicker">Q${n} · Step ${pos+1} of ${runSteps.length}</span><div class="topline">${previous}${next}</div></div>
    <h2>${E(name)}</h2><p>${E(description)}</p><div class="runbadges">${tag(k==='judge'?'Offline evaluation':k==='export'?'Export':u.sec==null?'Not called':k==='plan'?'Saved input':'Logged output',k==='judge'?'blue':'on')}${tag(module.engine)}${go('workflow/'+moduleId,'Module & prompts ↗')}</div>
    ${stats(info.stats)}<div class="rcost"><div class="topline"><span><b>${duration(u.sec)}</b> ${k==='judge'?'judge time':'stage time'}</span><span>${u.calls===0?'No metered chat call':`<b>${u.calls}</b> chat calls`}</span>${u.calls?`<span><b>${N(u.input)}</b> in</span><span><b>${N(u.output)}</b> out</span>`:''}</div><small>${E(timing)}</small></div>
    <div class="rbody stack">${runResult(q,k,info)}</div>
    <div class="rinspect">${runClaimTimeline(q)}${rawToggle}${detail('What the log can tell us',`<p>Source events are indexed from zero. Per-round ranks are reconstructed from stored document scores and stable ID ordering. Dense raw similarities and unfiltered keyword lists were not retained. The extra checks below the writer can involve multiple calls for one sentence. Draft proposals are not verified medical guidance.</p><p>Neither the short rewrite nor the trial-registry branch was used on the six demos. Learned action selection and automatic RSI are not in this trace. Only the final answer received a v2 score.</p>`)}</div>
    <div class="navpair">${previous}${next}</div></article></div>`;
}
function runClaimTimeline(q){
  const ids=Object.keys(q.candidates),def=q.qid==='PMT2_6'?'A2':ids.find(k=>q.candidates[k].action==='narrow')||ids.find(k=>k.startsWith('A'))||ids[0];
  return detail('Follow one candidate across all checks',`<select id="runClaim" aria-label="Trace candidate sentence">${opts(ids.map(k=>[k,`${k} · ${labels[q.candidates[k].action]}${q.candidates[k].final?' → S'+q.candidates[k].final:''}`]),def)}</select><div id="claimPath">${claimPath(q,def)}</div>`);
}
function claimPath(q,id){
  const events=q.execution.events, c=q.candidates[id], list=events.flatMap((z,i)=>z.sentence_id===id?[[z,i]]:[]);
  return `<div class="stack">${quote(c.text)}${map(list,([z,i])=>{
      let title=({locate_result:'Locate',readback:'Readback',check_sentence:'Support',check_revision:'Revision',claim_decision:'Decision'})[z.stage];
      let text=z.stage==='locate_result'?[z.response?.status,z.response?.missing,...z.flags].filter(Boolean).join(' · '):
        z.stage==='check_sentence'?[z.verdict.status,z.verdict.issue].filter(Boolean).join(' · '):
        z.stage==='check_revision'?(z.valid?'Approved':'Rejected')+': '+z.proposal:
        z.stage==='readback'?z.articles.map(a=>`${a.key}: ${a.scope} · ${a.spans.length} added lines`).join('; '):labels[z.action];
      return `<div class="rtrail"><span class="id">#${i} · ${title}</span><span>${E(text)}</span></div>`;
    })}${c.updated?quote(c.updated.text,'ref'):''}<b>${c.final?'Selected as S'+c.final:c.updated?'Verified but not selected':'Omitted'}</b>${c.final?snippets(c.updated.quotes):''}</div>`;
}
function runButtonForNode(id){
  const key=({start:'plan',search:'rank1',draft:'draft',expand:'hybrid',select:'focus_core',memory:'memory',writer:'focus_write',screen:'verify1',retry:'readback',read:'readback',recheck:'check_revision',decide:'claim_decision',pick:'final',output:'export'})[id];
  return key?runLink(6,key,'View Q6 output & metrics →','link gmore'):'';
}
function runButtonForModule(module){
  const q=runContext?.n||6;
  const chosen=runSteps.find(([key,,m])=>m===module&&key===runContext?.k)||runSteps.find(([,,m])=>m===module);
  const key=chosen?.[0]||({'v2-findings':'judge','v2-conflicts':'judge','v2-metrics':'judge','loss-audit':'judge'})[module];
  if(key)return runLink(q,key,`Q${q} · output & metrics →`,'link');
  return ['registry','focused-rewrite'].includes(module)?tag('Not used on the six demos'):'';
}
function initExecution(){
  const {q,n,k}=runContext;
  $('#runQuestion').onchange=e=>jump(`#workflow/run/${e.target.value}-${k}`);
  $('#runStep').onchange=e=>jump(`#workflow/run/${n}-${e.target.value}`);
  $('#runClaim').onchange=e=>$('#claimPath').innerHTML=claimPath(q,e.target.value);
  if(runList){
    drawRunRows();
    $('#rfind').oninput=e=>{runList.offset=0;runList.filter=e.target.value.toLowerCase().trim();drawRunRows()};
    $('#rback').onclick=()=>{runList.offset=Math.max(0,runList.offset-runList.limit);drawRunRows();$('#rfind').scrollIntoView({block:'center'})};
    $('#rmore').onclick=()=>{runList.offset+=runList.limit;drawRunRows();$('#rfind').scrollIntoView({block:'center'})};
  }
}
