'use strict';
const $=id=>document.getElementById(id);
const {items,keys,rules,batch}=JSON.parse($('packet').textContent);
const tags=['No tag','Study identity','Population','Endpoint','Timing or year','Measurement','Insufficient evidence','Overstatement','Target quality','Other'];
const labels=x=>[...rules[x.task].labels,'Unsure'];
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const list=(a,f)=>a.map(f).join('');
let rows=items.map(x=>({id:x.id,batch,decision:null,tag:tags[0],comment:'',advice:''}));
let index=0,dirty=false;
$('title').textContent=keys?'Calibration results':'Independent evidence review';
document.title=$('title').textContent+' · MedHarness';
$('intro').innerHTML=keys?'<div class="note"><b>Coordinator only · W11</b> · Keep this file separate from the review form. Import one return at a time. Only determined votes with a recorded comparator count toward agreement.</div><p class="hint">Targeted cases, not an accuracy estimate. Candidate checks include rules and model decisions. No scope judge was recorded.</p>':'<p>Review the excerpts first (1–16), then the question-based items (17–30). System decisions are withheld. Choose Unsure for unresolved ambiguity.</p><p class="hint"><b>Export before closing.</b> Responses stay in this tab. Import to resume. Return the export privately to the coordinator.</p>';
$('batch').textContent=batch.slice(0,12);
$('save').hidden=!!keys;
function evidence(x){
  const quotes=zs=>list(zs,(z,j)=>`<div class="quote"><small>Excerpt ${j+1}</small>${esc(z)}</div>`);
  const question=x.question?`<div class="note"><small>Research question</small>${esc(x.question)}</div>`:'';
  const paper=x.report?`<div class="note"><small>Published ${esc(x.report.year)} · PMID ${esc(x.report.pmid)}</small>${esc(x.report.title)}</div>`:'';
  const body=x.sentences?list(x.sentences,(s,i)=>`<div class="quote"><small>Sentence ${i+1}</small>${esc(s.text)}<details><summary>Read cited excerpts (${s.excerpts.length})</summary>${quotes(s.excerpts)}</details></div>`):quotes(x.excerpts);
  return `${question}<small>${x.sentences?'Provisional target':'Statement'}</small><p class="claim">${esc(x.text)}</p>${paper}${body}`;
}
function progress(){
  const n=rows.filter(r=>r.decision).length;
  $('count').textContent=`${n} reviewed · ${rows.filter(r=>r.decision==='Unsure').length} unsure · ${items.length-n} pending`;
  if(keys)return;
  $('meter').value=n;
  $('jump').innerHTML=list(items,(x,i)=>`<option value="${i}" ${i===index?'selected':''}>${rows[i].decision?'✓ ':''}${i+1} · ${esc(rules[x.task].name)}</option>`);
  for(const b of $('choices').children)b.setAttribute('aria-pressed',b.textContent===rows[index].decision);
  $('next').textContent=index<items.length-1?'Next →':n===items.length?'Export JSONL':'Next unanswered';
}
function mark(){dirty=true; $('text').value=''; $('message').textContent='Changes pending export.';progress();}
function show(i){
  index=i;
  const x=items[i],r=rows[i],rule=rules[x.task];
  $('body').innerHTML=`<select id="jump" aria-label="Choose item"></select><progress id="meter" max="${items.length}"></progress><div class="grid"><section><small>Item ${i+1} · ${esc(rule.name)}</small>${evidence(x)}</section>
    <section class="right"><h2>${esc(rule.ask)}</h2><p class="hint">${esc(rule.rule)}</p>
    <nav id="choices">${list(labels(x),s=>`<button>${esc(s)}</button>`)}</nav>
    <label for="tag">Main issue · optional</label><select id="tag">${list(tags,t=>`<option>${esc(t)}</option>`)}</select>
    <label for="comment">Comment · optional</label><textarea id="comment" rows="2" maxlength="1000" placeholder="Which detail matters most?"></textarea>
    <label for="advice">Suggested change · optional</label><textarea id="advice" rows="2" maxlength="1000" placeholder="How would you correct it?"></textarea>
    <nav class="row"><button id="back" ${i?'':'disabled'}>Previous</button><button id="clear">Clear vote</button><button id="next" class="primary"></button></nav><span class="hint">Use Export JSONL to save your responses.</span></section></div>`;
  for (const k of ['tag','comment','advice']){$(k).value=r[k];$(k).oninput=e=>{r[k]=e.target.value;mark()};}
  $('choices').onclick=e=>{if(e.target.tagName==='BUTTON'){r.decision=e.target.textContent;mark();}};
  $('clear').onclick=()=>{r.decision=null;mark()};
  $('jump').onchange=e=>show(+e.target.value);
  $('back').onclick=()=>show(i-1);
  $('next').onclick=()=>{
    const j=i<items.length-1?i+1:rows.findIndex(t=>!t.decision);
    if(j<0)download();else if(j===i)$('message').textContent='Choose a label or export the unfinished review.';else show(j);
  };
  progress();window.scrollTo(0,0);
}
function compare(){
  const stats=Object.fromEntries(Object.keys(rules).map(k=>[k,[0,0]]));
  const cards=list(items,(x,i)=>{
    const r=rows[i],k=keys[i],v=r.decision,known=v&&v!=='Unsure'&&k.label;
    const match=v===k.label, word=!v?'Pending':v==='Unsure'?'Unsure':!k.label?'Qualitative':match?'Agree':'Disagree';
    if(known){stats[x.task][1]++;stats[x.task][0]+=Number(match)}
    return `<details class="entry" ${known&&!match?'open':''}><summary><span class="line"><span>${i+1}. ${esc(rules[x.task].name)} · ${esc(k.question)} · ${k.arm} / ${k.position}</span><span class="${known&&!match?'warn':'good'}">${word}</span></span></summary><div class="grid"><div>${evidence(x)}</div><div><div class="note"><small>${esc(k.source)}</small><h2>${esc(k.label||'Not measured')}</h2>${esc(k.reason)}</div><small>Independent review</small><b>${esc(v||'Pending')} · ${esc(r.tag)}</b><div class="quote">Comment: ${esc(r.comment||'—')}</div><div class="quote">Advice: ${esc(r.advice||'—')}</div></div></div></details>`;
  });
  $('body').innerHTML=`<div class="tiles">${list(Object.entries(stats),([task,[a,n]])=>`<div class="tile"><small>${esc(rules[task].name)}</small><span class="fig">${n?`${a} / ${n}`:'—'}</span>${task==='scope'?'No comparator':'Exact matches'}</div>`)}</div>${cards}`;
  progress();
}
function download(){
  const txt=rows.map(x=>JSON.stringify(x)).join('\n')+'\n';
  $('text').value=txt;$('transfer').open=true;
  $('message').textContent='Export prepared, not sent. If the file did not download, select and copy the text above.';
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([txt],{type:'application/x-ndjson'}));
  a.download='review-'+batch.slice(0,12)+'.jsonl';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),4000);dirty=false;
}
function load(txt){
  try{
    if(txt.length>500000)throw Error();
    const data=txt.trim().split(/\r?\n/).map(t=>JSON.parse(t));
    if(data.length!==items.length||data.some((r,i)=>Object.keys(r).sort().join()!=='advice,batch,comment,decision,id,tag'||r.batch!==batch||r.id!==items[i].id||!tags.includes(r.tag)||!(r.decision===null||labels(items[i]).includes(r.decision))||[r.comment,r.advice].some(v=>typeof v!=='string'||v.length>1000)))throw Error();
    if(dirty&&!confirm('Replace unexported work with this file?'))return;
    rows=data;dirty=false;$('transfer').open=false;$('text').value='';
    if(keys)compare();else show(Math.max(0,rows.findIndex(r=>!r.decision)));
    $('message').textContent='One review loaded. Batch verified; reviewer identity is not authenticated.';
  }catch{$('message').textContent='Cannot load. Use an unmodified 30-row export for this batch.';}
}
$('load').onclick=()=>$('file').click();
$('file').onchange=async e=>{const file=e.target.files[0];e.target.value='';if(file)try{load(file.size<=500000?await file.text():'')}catch{$('message').textContent='Cannot read this file.'}};
$('paste').onclick=()=>load($('text').value);$('copy').onclick=()=>$('text').select();$('save').onclick=download;
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});
if(keys)compare();else show(0);
