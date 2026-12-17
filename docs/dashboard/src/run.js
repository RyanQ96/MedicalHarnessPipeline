// W6 run explorer. Stages group the archived events by function, not by wall time.
// A reranker's timer lives inside retrieve; split it out only for this display.
const runSteps = [
  ['plan','Search plan','plan','Start with the saved plan. No planner was called for this question.'],
  ['initial','Initial search','sparse-search','Run the planned queries and the original question on the article and passage indexes. The log retains the top input IDs for reranking, not every raw BM25 hit list.'],
  ['rank1','First article rerank','rerank','Score each shortlisted question–article pair jointly. Fuse its neural rank with the input ranking. The rest of the articles remain in the list.'],
  ['first','First evidence window','first-window','Pick spans from the first article pool. These lines, in order, are available to the first writer.'],
  ['draft','First draft','draft','Write candidates D1, D2, … with their original source references. These are not final answers.'],
  ['interval1','Draft interval checks','intervals','Check interval values against cited text before the next search.'],
  ['expand','Expansion leads','expand','Generate complementary searches from the question and original queries. Leads are hypotheses, not citable evidence.'],
  ['hybrid','Hybrid search','dense','Combine expanded keyword results with the original question’s dense hits. This run saved their order but not their raw dot products or a separate dense timer.'],
  ['rank2','Second article rerank','rerank','Rerank the new fused shortlist. A paper can be scored in both rounds.'],
  ['protected','Protected evidence','expanded-window','Keep previously cited spans, then fill unused slots. No writer ran on this intermediate window.'],
  ['route','Reading route','route','Use the question to select the reading strategy and propose focused queries.'],
  ['focus','Focused search','focus-search','Add a targeted PubMed search. Interleave its results with prior rankings and dense hits. No cross-encoder ran on this third search.'],
  ['focus_papers','Article shortlist','paper-selection','Combine model choices with protected anchors and fallbacks. Preview order is not the model’s final rank.'],
  ['focus_core','Core papers','paper-selection','Rank the shortlisted abstracts, then apply source reservations and the route’s paper cap. A protected source can outrank the model’s first choice.'],
  ['window','Focused evidence','deep-window','These are the actual ordered lines for the second writer. Lines kept aside for verification are not added to its input.'],
  ['memory','Result memory','result-memory','Extract individual result clauses before writing. A missing field is unknown. A hint may omit records for space; inspect the reconstructed writer request for what fit.'],
  ['focus_write','Focused proposal','deep-synthesis','Generate A1, A2, … from the focused evidence. The anchored hints supplement, not replace, numbered source lines.'],
  ['interval2','Proposal interval checks','intervals','Check the second writer’s intervals before combining the candidates.'],
  ['supplement','Verification memory','result-memory','Prepare records missing from the cited lines of either draft. These later extractions did not guide the focused writer.'],
  ['locate1','Locate original claims','locate','Find the result and any context behind a claim. A clean single line can bypass this locator; a multi-paper sentence may have multiple checks.'],
  ['verify1','First support checks','verify','Check the original citations and any separable clauses. A claim may instead go directly to readback after a rule or locator check.'],
  ['readback','Reopen cited papers','readback','One bounded readback per eligible candidate. Each paper records the scope searched and the extra lines returned. Abstract only does not mean the full paper lacks evidence.'],
  ['locate2','Locate after readback','locate','Check the candidate against the new context. Proposed corrections below are not necessarily accepted.'],
  ['check_revision','Revision fidelity','repair','An independent check tests whether each proposed revision preserves the finding. Passing this check alone is not enough.'],
  ['verify2','Support after readback','verify','Review the new citation sets, separate clauses or revised claims. Calls for different candidates may interleave.'],
  ['claim_decision','Claim decisions','repair','Compare every candidate before and after verification. Changing citations, revising text and being selected for the final answer are different events.'],
  ['final','Final selection','reconcile','Select checked sentences in output order. Accepted but unused draft sentences do not count as verification failures.'],
  ['export','Cited JSONL','export','Inspect the exported text, reference IDs and excerpts. Formatting and substring checks establish traceability, not scientific truth.'],
  ['judge','Offline Judge v2','v2-entailment','The evaluator now sees the local targets. This score is not an official result. Judge usage is separate from the generation totals.']
];
const runSections = {plan:'Initial draft',expand:'Acquire evidence',route:'Focus & write',supplement:'Verify candidates',claim_decision:'Finish & evaluate'};
let runContext = null, runList = null;
const runLink = (n,k,label,cls='link') => go(`workflow/run/${n}-${k}`,label,cls);
const duration = value => value==null?'Not logged':(value===0?'0 s':`${value.toFixed(3)} s`);
const sequenceNumber = n => String(n).padStart(2,'0');
const runId = id => /^\d+$/.test(id) ? pub(id) : /^PMC\d+$/.test(id) ? pmc(id) : E(id);
function runUsage(events){
  const usage=events.map(e=>e.usage).filter(Boolean);
  return {calls:usage.length, input:sum(usage,u=>u.prompt), output:sum(usage,u=>u.completion),
    sec:sum(events,e=>e.seconds),models:[...new Set(usage.map(u=>u.model))]};
}
function stepInfo(q, k){
  const x=q.execution, idx=x.groups[({rank1:'initial',rank2:'hybrid'})[k]||k]||[];
  const rows=idx.map(i=>x.events[i]), e=rows[0]||{}, s=runUsage(rows);
  const round=({initial:0,rank1:0,hybrid:1,rank2:1,focus:2})[k];
  const count=round==null?null:x.ranks[round].length;
  let stats=[];
  if (e.rerank) s.sec=k.startsWith('rank')?e.rerank.seconds:e.seconds-e.rerank.seconds;
  if (!rows.length) s.sec=null;
  if(k==='judge') Object.assign(s,runUsage(x.judge.usage.map(u=>({usage:u,seconds:u.seconds}))));
  const results=rows.flatMap(z=>z.results||[]), art=rows.flatMap(z=>z.articles||[]);
  const nr=v=>N(v), total=rows.length, ids=[...new Set(rows.map(z=>z.sentence_id).filter(Boolean))];
  const tally=(fn)=>rows.filter(fn).length;
  switch(k){
    case 'plan':stats=[[q.run.plan.queries.length,'Queries'],[q.run.plan.facets.length,'Facets'],[q.run.plan.min_year||'None','Year floor']];break;
    case 'initial':case 'focus':case 'hybrid':
      stats=[[nr(count),'Papers this round'],['+'+nr(e.new_docs),'New papers'],[nr(e.total_docs),'Unique so far']];break;
    case 'rank1':case 'rank2':stats=[[e.rerank.keys.length,'Pairs rescored'],[Math.ceil(e.rerank.keys.length/D.config.rerank.batch_size),'Batches'],[nr(count),'After fusion']];break;
    case 'first':case 'protected':case 'window':stats=[[e.spans.length,'Selected lines'],[e.pool.length,'Pool papers'],[nr(e.candidates),'Candidate spans']];break;
    case 'draft':case 'focus_write':stats=[[e.answer.length,'Sentences'],[new Set(e.answer.flatMap(v=>v.spans)).size,'Distinct cited lines'],[new Set(e.answer.flatMap(v=>v.spans).map(id=>x.spans[id].key)).size,'Papers cited']];break;
    case 'interval1':case 'interval2':stats=[[e.alerts.length,'Interval alerts'],[x.events[idx[0]-1].answer.length,'Sentences screened'],['Rules','Method']];break;
    case 'expand':stats=[[e.leads.length,'New leads'],[new Set(e.leads.map(v=>v.gap)).size,'Stated gaps'],[rows[1]?.action.kind==='SEARCH_EXPANDED'?'Search':'–','Action']];break;
    case 'route':stats=[[e.kind,'Route'],[e.queries.length,'Proposed queries'],[e.error?'Yes':'No','Router error']];break;
    case 'focus_papers':stats=[[e.keys.length,'Shortlisted'],[e.pool.length,'Previews'],[e.anchors.length,'Anchor leads']];break;
    case 'focus_core':stats=[[e.keys.length,'Core papers'],[q.shortlist.length,'Read abstracts'],[e.ranked.length,'Model placements']];break;
    case 'memory':case 'supplement':stats=[[results.length,'Result records'],[total,'Reader batches'],[new Set(rows.map(v=>v.key)).size,'Papers read']];break;
    case 'locate1':case 'locate2':stats=[[total,'Locator calls'],[ids.length,'Candidates'],[tally(z=>z.flags?.length),'Calls with flags']];break;
    case 'verify1':case 'verify2':stats=[[total,'Support checks'],[tally(z=>z.verdict.status==='supported'),'Supported checks'],[ids.length,'Candidates']];break;
    case 'readback':stats=[[total,'Candidates revisited'],[art.length,'Paper lookups'],[art.filter(a=>a.scope==='abstract_only').length,'Abstract only']];break;
    case 'check_revision':stats=[[total,'Fidelity checks'],[tally(z=>z.valid),'Passed'],[tally(z=>!z.valid),'Rejected']];break;
    case 'claim_decision':stats=[[total,'Draft candidates'],[q.n_valid,'Survived'],[total-q.n_valid,'Omitted']];break;
    case 'final':stats=[[q.selected.length,'Final sentences'],[q.n_valid-q.selected.length,'Eligible but unused'],[q.selected.filter(z=>z.startsWith('D')).length,'From first draft']];break;
    case 'export':stats=[[q.selected.length,'Sentence entries'],[D.answers.w6[q.qid].refs.length,'References'],[x.issues.length,'Verbatim issues']];break;
    case 'judge':stats=[[q.counts.covered+' / '+q.counts.reference,'Targets counted'],[dec(score('w6',qidx(q)).gnf1,4),'Grounded F1'],[q.facts.filter(f=>f.reads==='FF').length,'Both AI readers']];break;
  }
  return {idx,rows,e,s,stats,round,ids};
}
function runBooks(q,keys){
  return map(keys,id=>`<div class="rbook">${runId(id)} <span>${E(q.execution.titles[id]?.[0]||'No indexed title')}</span></div>`);
}
function spanOutput(q,ids){
  return snippets(ids.map(id=>q.execution.spans[id]).filter(Boolean));
}
function runPaged(rows,placeholder,head,render,limit=10){
  runList={rows,head,render,limit,offset:0,filter:''};
  return `<div class="rcollection"><div class="actionrow"><input id="rfind" type="search" placeholder="${E(placeholder)}" aria-label="${E(placeholder)}"><span id="rpage" class="micro"></span></div><div id="rrows"></div><div class="actionrow"><button class="btn compact" id="rback">← Previous rows</button><button class="btn compact" id="rmore">Next rows →</button></div></div>`;
}
function drawRunRows(){
  let p=runList;if(!p||!$('#rrows'))return;
  let hits=p.filter?p.rows.filter(z=>z.search.toLowerCase().includes(p.filter)):p.rows;
  let rows=hits.slice(p.offset,p.offset+p.limit);
  $('#rrows').innerHTML=rows.length?(p.head?table(p.head,rows.map(p.render)):map(rows,p.render)):'<p class="hint">No matching rows.</p>';
  $('#rpage').textContent=hits.length?`${p.offset+1}–${N(p.offset+rows.length)} of ${N(hits.length)}`:'0 matches';
  $('#rback').disabled=!p.offset;$('#rmore').disabled=p.offset+p.limit>=hits.length;
}
function articleRows(q,e,round,view){
  const x=q.execution,rr=e.rerank,ranked=x.ranks[round];
  const ranks=new Map(ranked.map(([key,sc],j)=>[key,[j+1,sc]]));
  const neural=new Map((rr?.keys||[]).map((id,i)=>({id,i:i+1,v:rr.logits[i]})).sort((a,b)=>b.v-a.v).map((z,i)=>[z.id,{...z,neural:i+1}]));
  const dense=new Map((e.dense_hits||[]).map((id,j)=>[id,j+1]));
  const rows=(view==='input'?rr.keys:view==='dense'?e.dense_hits:ranked.map(r=>r[0])).map((id,i)=>{
    const [title,year]=x.titles[id]||['',null];const [rank,score]=ranks.get(id)||[];
    const hit=neural.get(id);return {id,title,year,rank,score,hit,dense:dense.get(id),search:`${id} ${title} ${year||''}`};
  });
  const head=view==='dense'?['Dense','Article','Fused rank']:view==='input'?['Input','Article','Neural','Final rank']:rr?['Final','Article','Input','Logit','Neural','RRF']:['Rank','Article','RRF'];
  return runPaged(rows,'Search by title, year or ID',head,r=>{
    const p=`<div class="rarticle">${runId(r.id)} <span class="hint">${r.year||''}</span><br>${E(r.title||'No indexed title')}</div>`;
    if(view==='dense')return [r.dense,p,r.rank];
    if(view==='input')return [r.hit.i,p,r.hit.neural,r.rank];
    return rr?[r.rank,p,r.hit?.i??'–',r.hit?dec(r.hit.v):'–',r.hit?.neural??'–',dec(r.score,5)]:[r.rank,p,dec(r.score,6)];
  });
}
function runLines(q,e){
  const rows=e.spans.map((id,i)=>{const t=q.execution.spans[id];return {t,i,id,search:[id,t.key,t.text,t.section].join(' ')};});
  return runPaged(rows,'Search text, span ID or paper',null,({t,id,i})=>`<div class="proof"><div class="topline"><b class="id">${e.retained?'#':'E'}${i+1}</b>${runId(t.key)}${tag(e.retained?(e.retained.includes(id)?'Retained':e.acquired.includes(id)?'Acquired':'Revisited'):t.view,'blue')}<span class="file">${E(id)}</span></div><p>${E(t.text)}</p></div>`,8);
}
function runCandidate(q,id){
  const c=q.candidates[id];return `<div class="proof"><div class="topline"><b class="id">${id}</b><span class="micro">${c.quotes.length} source lines</span></div><p>${E(c.text)}</p><div class="mt8">${detail('Original citations',snippets(c.quotes))}</div></div>`;
}
function traceCheck(q,e){
  const orig=q.candidates[e.sentence_id];let text='',result='',witness=[],badges=[];
  if(e.stage==='locate_result'){
    const v=e.response||{};text=orig.text;badges=[e.action,v.status||'No status',...(e.flags||[])];witness=e.witness;
    result=`${v.missing?`<p><b>Locator note:</b> ${E(v.missing)}</p>`:''}${v.narrower?`<p><b>Proposed wording:</b> ${E(v.narrower)}</p>`:''}`;
  }else if(e.stage==='check_sentence'){
    text=e.candidate.text;witness=e.candidate.spans;const v=e.verdict;badges=[e.action,v.status,...(v.flags||[])];
    result=(v.issue?`<p>${E(v.issue)}</p>`:'')+(v.repair?`<p>Suggested change: ${E(v.repair)}</p>`:'');
  }else{
    text=orig.text;badges=[e.valid?'Fidelity passed':'Fidelity rejected'];result=`<p><b>Revision:</b> ${E(e.proposal)}</p>`;
  }
  return `<div class="proof"><div class="tags"><b class="id">${E(e.sentence_id)}</b>${map(badges,b=>tag(b,['supported','Fidelity passed'].includes(b)?'on':''))}</div><p>${E(text)}</p>${result}<div class="hint mt8">${e.usage?`${N(e.usage.prompt)} in · ${N(e.usage.completion)} out · `:''}${duration(e.seconds)}</div>${witness.length?`<div class="mt8">${detail('Evidence checked · '+witness.length,spanOutput(q,witness))}</div>`:''}</div>`;
}
function runResult(q,k,info){
  const {rows,e,round,idx}=info,x=q.execution,n=qidx(q),answer=D.answers.w6[q.qid];
  const queries=a=>`<ol>${map(a,s=>`<li>${E(s)}</li>`)}</ol>`;
  if(!rows.length&&!['export','judge'].includes(k))return note('Not called','No additional batch was logged for this component. This is not a zero-cost model call.');
  switch(k){
    case 'plan':return `<h3>Search queries</h3>${queries(e.plan.queries)}<h3>Facets to cover</h3>${queries(e.plan.facets)}`;
    case 'initial':case 'hybrid':return `<div class="tags">${tag(e.queries.length+' lexical queries')}${tag(e.dense_hits.length+' admitted dense hits','blue')}${tag(e.rerank.keys.length+' pairs sent to rerank')}</div>${detail('Lexical queries',queries(e.queries))}${k==='hybrid'?`<p>Dense search used the original question. The list below is ordered by vector retrieval rank after eligibility checks. Its last column shows the subsequent fused rank.</p>${articleRows(q,e,round,'dense')}`:`<p>Input rank is the first fusion of the keyword results. Neural and final ranks show what happened in the next step.</p>${articleRows(q,e,round,'input')}`}`;
    case 'rank1':case 'rank2':return `<p>The cross-encoder reads the question together with title, abstract and at most one retrieved passage, truncated to 512 tokens per pair. A dash means the article did not receive a neural score.</p>${detail('How rank and score differ',`<p>Input rank is the pre-rerank position. The logit is a relevance score, not a probability. Final rank uses 1/(12 + input rank) plus 0.9/(12 + neural rank) when scored. Input positions beyond the logged shortlist are not displayed. RRF values come from the saved per-round document scores.</p>`)}${articleRows(q,e,round,'fused')}`;
    case 'first':case 'protected':case 'window':return `${k==='protected'?`<div class="tags">${tag(e.retained.length+' retained','on')}${tag(e.acquired.length+' acquired')}${tag(e.revisited.length+' revisited')}</div>`:''}${k==='window'?`<div class="tags">${tag(N(e.chars)+' characters')}${tag(e.retained_for_verification.length+' extra lines reserved for checking')}</div>${detail('Reserved for verification, not appended to this writer request',spanOutput(q,e.retained_for_verification))}`:''}${detail('Article pool · '+e.pool.length,runBooks(q,e.pool))}${runLines(q,e)}`;
    case 'draft':case 'focus_write':return `${k==='focus_write'?detail('Reconstructed writer request and schema',packetView(q)):''}${map(e.answer,(_,i)=>runCandidate(q,(k==='draft'?'D':'A')+(i+1)))}`;
    case 'interval1':case 'interval2':return e.alerts.length?copyblock(JSON.stringify(e.alerts,null,2)):note('No interval changes','The checker returned an empty alert list. This does not establish that every number or claim was correct.');
    case 'expand':return table(['Gap proposed by the model','New search'],e.leads.map(z=>[E(z.gap),E(z.query)]));
    case 'route':return `<div class="tags">${tag(e.kind,'on')}</div>${queries(e.queries)}<p class="hint">The following search can also add literature-derived acronyms and the original question.</p>`;
    case 'focus':return `${n===6?note('Q6 · How the second review surfaced','The acronym search “WHI MHT” returned PMID 41379766 at position 4. That review appeared only in this third round. Its abstract later supplied the age condition.'):''}${detail('Queries and individual hit lists',map(e.searches,h=>detail(E(h.query)+' · '+h.hits.length+' hits',runBooks(q,h.hits))))}${articleRows(q,e,round,'focus')}`;
    case 'focus_papers':return `${table(['Shortlist','Paper','Model pick','Anchor'],e.keys.map((id,i)=>[i+1,runId(id)+'<br>'+E(x.titles[id][0]),e.picks.indexOf(id)+1||'–',e.anchors.includes(id)?'Yes':'No']))}${detail('All preview papers · '+e.pool.length,runBooks(q,e.pool))}`;
    case 'focus_core':return `${n===6?note('Q6 · An anchor changed the order','The model put 41379766 third. The clinical route reserved the first slot for the leading shortlisted review, so this paper stayed in the two-paper window.'):n===5?note('Q5 · The opposite outcome','The model put ASPREE (40796244) third and there was no reserved slot for it. The two-paper cap excluded it.','warn'):''}${table(['Paper','Model rank','Final slot'],q.run.picks.map(z=>[runId(z.pmid)+'<br>'+E(z.title),z.rank||'–',e.keys.indexOf(z.pmid)+1||'Not kept']))}${detail('Abstract selection rules','<p>The model’s ranked list can be shorter than the eight-paper input. A missing rank does not mean the abstract was not shown. Reserved papers come first, then the ranked and remaining candidates up to the configured limit.</p>')}`;
    case 'memory':case 'supplement':{
      const records=rows.flatMap(z=>z.results);return `<div class="tags">${tag(sum(rows,z=>z.sources.length)+' source lines')}${tag(rows.filter(z=>!z.results.length).length+' empty batches')}${tag(rows.filter(z=>z.error).length+' errors')}</div>`+(!records.length?'<p>No results extracted.</p>':runPaged(records.map(r=>({r,search:JSON.stringify(r)})),'Find result, field or PMID',null,({r})=>`<div class="proof"><div class="topline">${runId(r.key)}<span class="file">${E(r.span)} · ${r.start}:${r.end}</span></div><p class="quote">${E(r.quote)}</p><div class="mt8">${table(['Located field','Verbatim value'],Object.entries(r.fields).map(([name,v])=>[E(name),E(v.text)]))}</div><p class="hint">Not retained: ${E(r.rejected.join(', ')||'None')}</p>${detail('Source and offsets',spanOutput(q,[r.span])+copyblock(JSON.stringify(r,null,2)))}</div>`,5));
    }
    case 'locate1':case 'verify1':case 'locate2':case 'check_revision':case 'verify2':return map(rows,z=>traceCheck(q,z));
    case 'readback':return map(rows,z=>`<div class="proof"><div class="topline"><b class="id">${z.sentence_id}</b>${tag(z.articles.length+' paper lookups')}</div><p>${E(q.candidates[z.sentence_id].text)}</p>${map(z.articles,a=>`<div class="mt8">${detail(E(a.key)+' · '+E(a.scope.replaceAll('_',' '))+' · '+a.spans.length+' extra lines',`<div class="tags">${tag(a.passages+' passages')}${tag(a.body_passages+' body passages')}${tag(a.candidates+' candidate lines')}${a.reason?tag(a.reason,'warn'):''}</div>`+spanOutput(q,a.spans))}</div>`)}</div>`);
    case 'claim_decision':return `<div class="tags">${map(Object.entries(q.run.actions),([name,v])=>tag(`${labels[name]} · ${v}`,name==='omit'?'warn':'on'))}</div>`+map(rows,z=>cand(q,z.sentence_id));
    case 'final':return `<p>${q.selected.map((key,i)=>`${key} → S${i+1}`).join(' · ')}</p>${sentenceRows(answer)}${detail('Every candidate, including eligible but unused sentences',table(['ID','Decision','Eligibility','Output'],Object.entries(q.candidates).map(([id,c])=>[id,labels[c.action],E(e.decisions[id]),c.final?'S'+c.final:'–'])))}`;
    case 'export':return `<div class="reftext">${E(answer.text)}</div>${detail('Exact JSONL fields · formatted for reading',copyblock(JSON.stringify({metadata:x.metadata,response_str:answer.text,sentences:answer.s.map(({text,supported_citations},i)=>({['sentence'+(i+1)]:{text,supported_citations}})),references:answer.refs},null,2)))}`;
    case 'judge':{
      const r=score('w6',n);return `${table(['GNP','GNR','GNF1','CCA','Conflict TP / FP / FN'],[[r.gnp,r.gnr,r.gnf1,r.cca,[r.tp,r.fp,r.fn].join(' / ')]])}<p class="hint">${r.matched}/${r.output} claims counted; ${r.covered}/${r.reference} distinct targets covered. The archived score uses CCA = 1 for two empty conflict sets. AI readings are not medical adjudications.</p>${map(q.facts,f=>`<div class="arow"><span class="id">${f.key}</span>${go('audit/'+f.id,E(f.target),'tar')}${stageTag(f)}</div>`)}${detail('Split claims and support checks',map(q.claims,c=>`<div class="proof"><div class="tags">${tag('S'+c.sentence)}${tag(c.supported?'Supported':'Not supported',c.supported?'on':'warn')}${tag(c.nuggets.join(', ')||'No match')}</div><p>${E(c.text)}</p></div>`))}${go('scoring/'+n,'Open the scoring lab →')}`;
    }
  }
}
