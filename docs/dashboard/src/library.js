// Shared by the dashboard and the reading-only copy. No judgments in this dataset.
const lib = (() => {
  const records = D.library;
  const isOfficial = x => x.cohort === 'SPARK';
  const ordinary = records.filter(x=>!x.control && !x.component);
  const components = records.filter(x=>x.component);
  const examples = ordinary.filter(isOfficial);
  const trials = records.filter(x=>x.control);
  const get = sel => document.querySelector(sel);
  const esc = v => String(v??'').replace(/[&<>"']/g, c=>({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
  const unique = a => [...new Set(a)];
  const opt = (key,text,active) => `<option value="${esc(key)}" ${active?'selected':''}>${esc(text)}</option>`;
  const types = [['all','End-to-end questions'],['official','SPARK · competition'],['project','MedHarness · project'],['component','W19 & W19B · Verification'],['test','W15 · Test claims']];
  const state = {filter:'all',cohort:'',query:'',active:'',seq:0};
  const allowed = item => (state.filter==='test' ? item.control : state.filter==='component' ? item.component : !item.control && !item.component)
    && (state.filter!=='official'||isOfficial(item))
    && (state.filter!=='project'||!isOfficial(item))
    && (!state.cohort || item.cohort===state.cohort)
    && (item.question+' '+item.id+' '+item.origin).toLowerCase().includes(state.query.trim().toLowerCase());
  function shell(){
    return `<div class="qa">
      <div class="kicker eyeline">Reading library · Task 2</div>
      <h1>Questions, answers &amp; references</h1>
      <p class="qaIntro">Trace the origin of each question, read the sample or local reference, and open the evidence cited by each answer. This unblinded collection is for discussion after independent review.</p>
      <div class="qaPills">
        ${types.map(([k,t],i)=>`<button data-filter="${k}" aria-pressed="${state.filter===k}">${t} <b>${[ordinary.length,examples.length,ordinary.length-examples.length,components.length,trials.length][i]}</b></button>`).join('')}
      </div>
      <div class="qaGrid">
        <aside class="qaList">
          <label for="qaSearch">Find a question</label>
          <input id="qaSearch" type="search" placeholder="Topic, study or ID" value="${esc(state.query)}">
          <label for="qaCohort">Question source</label><select id="qaCohort"></select>
          <div class="qaCount" id="qaCount" aria-live="polite"></div>
          <div id="qaRail" role="navigation" aria-label="Matching questions"></div>
        </aside>
        <article id="qaView" aria-live="polite"></article>
      </div></div>`;
  }
  function source(ref){
    const id = String(ref.id||'');
    const m = id.match(/(?:PMID[: ]+\s*|^)(\d{5,9})\b/i);
    const c = id.match(/PMC\d+/i);
    const address = m?'https://pubmed.ncbi.nlm.nih.gov/'+m[1]+'/':c?'https://pmc.ncbi.nlm.nih.gov/articles/'+c[0].toUpperCase()+'/':'';
    const label=address?`<a target="_blank" rel="noreferrer noopener" href="${address}">${esc(id)} ↗</a>`:esc(id);
    return `<div class="qaSource"><b>${label}</b>${ref.title?`<div>${esc(ref.title)}</div>`:''}<div class="qaQuote" lang="en">${esc(ref.text)}</div></div>`;
  }
  function rows(q,items,mark){
    return items.map((entry,n)=>{
      const cited=entry.refs.map(i=>q.references[i]);
      const refs=!cited.length&&q.component&&mark==='T'?'':cited.length?`<details class="qaRefs"><summary>View references · ${cited.length}</summary>${cited.map(source).join('')}</details>`:'<div class="hint">No excerpt attached to this record.</div>';
      return `<div class="qaSentence"><span>${mark}${n+1}</span><div>${esc(entry.text)}${refs}</div></div>`;
    }).join('');
  }
  function render(q,choice) {
    const sp=isOfficial(q);
    const tone=q.control?'check':sp?'spark':'internal';
    const badge=q.component?q.cohort+' · Verification study':q.control?'Synthetic verifier check':sp?'Competition question':'MedHarness question · '+q.cohort;
    const intro = `<div class="qaOrigin"><b class="${tone}">${esc(badge)}</b><code>${esc(q.id)}</code></div>
      <h2>${esc(q.question)}</h2>
      <p class="hint">${esc(q.origin)}${q.note?' · '+esc(q.note):''}</p>`;
    const sample=sp?`<section class="qaPanel qaExample">
      <div class="qaOrigin"><b class="spark">SPARK · supplied by the competition</b></div>
      <h3>Example answer &amp; bibliography</h3>
      <div class="qaQuote">${esc(q.official)}</div>
      <details><summary>Supplied reference records · ${q.officialRefs.length}</summary>${q.officialRefs.map(source).join('')}</details></section>`:'';
    const targets=q.targets.length?`<details class="qaPanel qaTarget" ${sp?'':'open'}>
      <summary>MedHarness · local reference targets (${q.targets.length})</summary>
      <p class="hint">${sp?'The team derived these targets from the example for local scoring. SPARK supplied the prose above.':'The team prepared these provisional targets for internal evaluation.'} The excerpts show the evidence available for review. Other sources may support the same claim.</p>
      ${rows(q,q.targets,'T')}</details>`:'';
    const answer=q.answers.length?`<section class="qaPanel" id="qaOutput">
       <div class="qaOrigin"><b class="${q.control?'check':'internal'}">${q.component?'MedHarness · component study':q.control?'May be deliberately incorrect':'MedHarness · generated output'}</b></div>
       <div class="qaPair"><h3>${q.component?'Input and verified outputs':q.control?'Test claims':'Recorded answers'} · ${q.answers.length}</h3>
         ${q.answers.length>1?'<label class="qaCompare"><input id="qaCompare" type="checkbox"> Compare two</label>':''}</div>
       <p class="hint">${q.component?'Compare F with any output to see which details survived verification.':q.control?'These claims are intended to challenge a verifier. They must not be used as medical guidance.':'Each entry retains its run label. Some variants reuse the same answer. Round labels below refer to answer generation, independently of the question source.'}</p>
       <div id="qaAnswers"><div id="qaLeft"></div><div id="qaRight" hidden></div></div></section>`:'<p>No system response was preserved for this question.</p>';
    get('#qaView').innerHTML=intro+sample+targets+answer;
    if(!q.answers.length) return;
    const arms=unique(q.answers.map(a=>a.round));
    function column(id,slot){
      const el=get(id);
      el.innerHTML=`<div class="qaPick"><label>Answer round<select class="qaRound">${arms.map(a=>opt(a,a,a===q.answers[slot].round)).join('')}</select></label>
        <label>Variant<select class="qaVariant"></select></label></div><div class="qaBody"></div>`;
      const round=el.querySelector('.qaRound'), variant=el.querySelector('.qaVariant');
      function body(){
        const a=q.answers[+variant.value];
        el.querySelector('.qaBody').innerHTML=`<h4>${esc(a.round)} · ${esc(a.name)}</h4>
          ${a.note?`<p class="hint">${esc(a.note)}</p>`:''}
          ${a.sentences.length?rows(q,a.sentences,'S'):'<p class="hint">Empty answer recorded. No submitted sentences.</p>'}`;
      }
      function choices(index) {
        variant.innerHTML=q.answers.map((a,i)=>a.round===round.value?opt(i,a.name,i===index):'').join('');
        body();
      }
      choices(slot);
      round.onchange=()=>choices(-1);
      variant.onchange=body;
    }
    const [round,...labels]=(choice||'').split('-');
    const slots=labels.map(label=>q.answers.findIndex(a=>a.round===round&&a.name.startsWith(label+' · ')));
    const pair=slots.length===2&&slots[0]!==slots[1]&&slots.every(i=>i>=0);
    column('#qaLeft',pair?slots[0]:0);
    const compare=get('#qaCompare');
    if(compare)compare.onchange=()=>{
      const right=get('#qaRight');
      right.hidden=!compare.checked;
      get('#qaAnswers').classList.toggle('pair',compare.checked);
      if(compare.checked&&!right.children.length){
        const i=+get('#qaLeft .qaVariant').value;
        column('#qaRight',pair?slots[1]:(i+1)%q.answers.length);
      }
    };
    if(pair)compare.click();
  }
  function rail(){
    const filtered=records.filter(allowed);
    get('#qaCount').textContent=filtered.length+' matching question'+(filtered.length===1?'':'s');
    get('#qaRail').innerHTML=filtered.map(r=>`<button data-qid="${esc(r.id)}" aria-pressed="${state.active===r.id}">
      <span>${esc(r.cohort)} · ${esc(r.id)}</span>${esc(r.question)}</button>`).join('')||'<p>Try another term or source.</p>';
    return filtered;
  }
  async function load(item,scroll=false,choice) {
    const ticket=++state.seq;
    state.active=item?.id||'';
    get('#qaRail').querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.qid===state.active)));
    const view=get('#qaView');
    view.innerHTML=item?'<p>Loading recorded evidence…</p>':'<p>Choose another search term to see questions.</p>';
    if(!item)return;
    try {
      const raw=Uint8Array.from(atob(item.data),ch=>ch.charCodeAt(0));
      const text=await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream('gzip'))).text();
      if(ticket!==state.seq||!view.isConnected)return;
      render(JSON.parse(text),choice);
      if(scroll)view.scrollIntoView({block:'start',behavior:'instant'});
    }catch(e){if(ticket===state.seq&&view.isConnected)view.textContent='Could not open this record. Use a current browser. '+e.message;}
  }
  function setSource(){
    const original=state.query;
    state.query='';
    const keep=state.cohort;
    state.cohort='';
    const values=unique(records.filter(allowed).map(r=>r.cohort));
    state.query=original;
    state.cohort=values.includes(keep)?keep:'';
    get('#qaCohort').innerHTML=opt('', 'All available sources',!state.cohort)+values.map(k=>opt(k,k,state.cohort===k)).join('');
  }
  function start(id,choice){
    const item=records.find(r=>r.id===id);
    if(item&&!allowed(item)){state.filter=item.component?'component':item.control?'test':'all';state.cohort='';state.query='';get('#qaSearch').value='';}
    const sync=()=>document.querySelectorAll('.qa [data-filter]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.filter===state.filter)));
    function update(active,initial) {
      const choices=rail();
      const selected=choices.find(x=>x.id===active)||choices[0];
      load(selected,false,initial);
      const b=get('#qaRail [aria-pressed=true]');
      if(b)get('#qaRail').scrollTop=b.offsetTop-12;
      try{history.replaceState(null,'',selected?'#library/'+selected.id+(initial?'/'+initial:''):'#library')}catch{}
    }
    setSource();sync();update(item?.id||state.active,item&&choice);
    get('#qaCohort').onchange=e=>{state.cohort=e.target.value;update(state.active)};
    get('#qaSearch').oninput=e=>{state.query=e.target.value;update(state.active)};
    get('#qaRail').onclick=e=>{
      const button=e.target.closest('button');
      if(!button)return;
      const r=records.find(x=>x.id===button.dataset.qid);
      try{history.replaceState(null,'','#library/'+r.id)}catch{}
      load(r,true);
    };
    document.querySelectorAll('.qa [data-filter]').forEach(b=>b.onclick=()=>{
      state.filter=b.dataset.filter;state.cohort='';state.query='';get('#qaSearch').value='';
      setSource();sync();update();
    });
  }
  return {shell,start};
})();
