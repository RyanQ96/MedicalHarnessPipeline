// The scorecard and its question notebook share an offline, hash-addressable file.
function notebookWeek(id) {
  return Object.hasOwn(D.books, id) ? String(id) : '19';
}

function notebook(id) {
  const week = notebookWeek(id);
  const nav = Object.keys(D.books).reverse().map(w =>
    chip('notebook/'+w,'W'+w,w===week)).join('');
  return '<div class="bookHead"><div><div class="kicker">W'+week+' · Research notebook</div>'+
    '<h1>Answers, evidence and decisions</h1></div>'+
    go('rounds/'+week,'← Back to W'+week+' results','btn')+'</div>'+
    '<div class="chips mb">'+nav+'</div>'+
    '<div id="loadingBook" role="status">Opening archived questions…</div>'+
    '<iframe id="studyBook" title="W'+week+' interactive research notebook" sandbox="allow-scripts"></iframe>';
}

window.openRoundCase = (week, question, arm) => {
  jump('#notebook/'+week+'/'+question+'-'+arm);
};

// Concatenate only a validated question number and arm with the archived script.
function openInBook(week, target) {
  const match=/^(\d{1,2})-([A-Z]\d?)$/.exec(target||'');
  if(!match) return '';
  const q=Number(match[1]), arm=match[2], cohort=D.rounds[week];
  if(q<1 || q>cohort.n) return '';
  const known=week==='15' ? cohort.totals.some(t=>t.base===arm) : Object.hasOwn(cohort.totals,arm);
  if(!known) return '';
  // Both verification panels use the same controls. The iframe selects its own data.
  const controls=cohort.kind==='component'?19:Number(week);
  return '('+function(w,n,a){
    function setValue(selector, value) {
      const el=document.querySelector(selector);
      if(el && Array.from(el.options).some(option=>option.value===value)){
        el.value=value;
        el.dispatchEvent(new Event('change'));
      }
    }
    if(w===15) setValue('#base',a);
    if(w===19) setValue('#pair',({A:'M-A',M:'M-A',I:'I-M',P:'P-I'})[a]);
    else if(w===18) setValue('#pair',a[0]+'1-'+a[0]+'3');
    else if(w>=16) setValue('#pair',a==='A' ? (w===16?'C-A':'R-A') : a+'-A');
    const picker=document.querySelector(w<15?'select':'#pick');
    picker.selectedIndex=n-1;
    picker.dispatchEvent(new Event('change'));
    if(w<15) Array.from(document.querySelectorAll('.controls button')).find(b=>b.value===a)?.click();
    requestAnimationFrame(()=>window.scrollTo(0, Math.max(0,
      (picker.closest('.controls')||picker).getBoundingClientRect().top + window.scrollY - 36)));
  }.toString()+')('+controls+','+q+',"'+arm+'");';
}

async function loadNotebook(id,target) {
  const week=notebookWeek(id);
  const frame=$('#studyBook'), status=$('#loadingBook');
  try {
    const compressed=Uint8Array.from(atob(D.books[week].data),x=>x.charCodeAt(0));
    const stream=new Blob([compressed]).stream().pipeThrough(new DecompressionStream('gzip'));
    const html=await new Response(stream).text();
    if(!frame.isConnected) return;
    const focus=openInBook(week,target);
    frame.srcdoc=focus ? html.replace('</body>',()=>'<script>'+focus+'<\/script></body>') : html;
    status.hidden=true;
  } catch(error) {
    status.textContent='Could not open this notebook. Try a current version of Chrome, Firefox, Edge or Safari.';
    frame.hidden=true;
  }
}
