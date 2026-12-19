// Archive view. W15 reports additions and W19 measures verification alone.
function rounds(id, arg) {
  const chronology = {
    12: {
      label:'Mixed findings', title:'Can a graph help explain disagreements?', pick:'G',
      arms:{A:'W11 control', R:'Raw excerpts', F:'Flat second read', T:'Study table', G:'Linked graph'},
      design:'Four displays share the same candidate pool. The table and graph encode the same study links. The W11 control uses a smaller evidence budget.',
      verdict:'The graph recognized five of nine disagreements and made one incorrect comparison. It gained nine targets over A and lost six. Full sentence support fell from 62/70 to 76/91.',
      next:'Preserve the context on each side of a comparison. Q13 shows why a difference between two genetic interventions can be mistaken for conflicting evidence.'
    },
    13: {
      label:'Policy timing', title:'When should a policy act?', pick:'B',
      arms:{A:'W12 candidate', B:'S1 · up to 2 steps', V:'Static pair audit', C:'Late policy · 1 step', D:'Late policy · 2 steps', E:'Late policy · 4 steps'},
      design:'S1 can search and rewrite before verification. The late policy revisits available reports after verification. The two policies have different actions and budgets.',
      verdict:'S1 gained six targets over A. Both placed the same 43 reference papers in the final windows. The late policy produced identical final answers at one, two and four steps.',
      next:'Separate retrieval, memory and repeated writing. Only one of 61 late attempts for E changed an answer. Every arm also had one empty answer.'
    },
    14: {
      label:'Rewriting', title:'What changes when the evidence stays fixed?', pick:'B2',
      arms:{A:'W12 candidate', B1:'Fixed · 1 draft', B2:'Fixed · 2 drafts', C1:'Fixed + memory · 1', C2:'Fixed + memory · 2', D1:'S1 actions · 1', D2:'S1 actions · 2', E1:'S1 + memory · 1', E2:'S1 + memory · 2'},
      design:'B repeats the same instruction on the same early evidence. C adds memory. D replays the actions chosen by E without early memory. Numbers count extra steps.',
      verdict:'The primary S1 comparison E2 gained one target over A and triggered a false alarm on a control. B2 gained four targets but fell short on citation support. No variant passed every check.',
      next:'Check how often the verifier rejects relevant evidence. Fixed-input repeats also changed wording in 31 of 36 drafts, so variation alone can move scores.'
    },
    15: {
      label:'Rechecks', title:'Can a single recheck recover a useful finding?',
      design:'Replay the same 18 W14 questions from three frozen starting points. A single action can add up to two single-report sentences. The earlier answer stays intact.',
      verdict:'After confirmation, recheck, rule and model added the same four targets to A. The model spent 67,317 extra tokens. Recheck alone spent 27,388.',
      next:'Carry the confirmed recheck into a fresh comparison. Both readers found only three of the four additions useful, even though all four passed the sentence screen.'
    },
    16: {
      label:'Late graph', title:'Can a late edit recover missing study conditions?', pick:'C',
      arms:{A:'Frozen baseline', R:'Raw lines', B:'Study table', C:'Late graph', D:'Graph + planning'},
      design:'All editors start from the same answer. They can add a phrase to a single-report sentence. D adds a checklist of missing conditions before editing.',
      verdict:'The primary comparison D tied A. C gained four targets, all on Q6. Three added trial identifiers helped readers assign a fourth result using adjacent context.',
      next:'Check study identity before drafting. The checklist assigned a second analysis to the wrong trial. The year rule blocked both edits before source checking.',
      cases:[[6,'C','Q6 · restored identity'],[6,'D','Q6 · wrong assignment'],[3,'C','Q3 · missing criteria']]
    },
    17: {
      label:'Early graph', title:'What happens when study conditions reach the first draft?', pick:'R',
      arms:{A:'Frozen baseline', C:'Late graph', D:'Graph + planning', R:'Early graph', B:'Early graph + audit'},
      design:'The initial 432 excerpts were identical across A and R. R introduced question links, new writing instructions and additional context during reading. B adds an audit of cross-paper claims.',
      verdict:'R gained five targets and lost two. Three gains already had one positive reader vote in A. The support screen accepted every sentence used to award those gains. Three additional partial ratings came from Q7, Q10 and Q11, where coverage stayed flat.',
      next:'Keep the default. R returned one blank answer. The audit in primary arm B was inconclusive on all six cross-paper sentences and left R unchanged. The contribution of early links remains unresolved.',
      cases:[[8,'R','Q8 · 12-hour window'],[3,'R','Q3 · lost threshold'],[5,'R','Q5 · empty answer'],[11,'R','Q11 · missing citation']]
    },
    18: {
      label:'Draft count', title:'How much does the first draft matter?', pick:'A1',
      arms:{A3:'Baseline · three drafts', A1:'Baseline · one draft', R3:'Early graph · three drafts', R1:'Early graph · one draft'},
      design:'In each pair, the same writer saw the same evidence three times. The one-draft path starts with the first recorded answer. The three-draft path keeps the last valid answer without ranking the drafts. We reran the later stages for both paths, sharing results for identical deterministic requests.',
      verdict:['A','R'].map(k=>{
        const totals=D.rounds[18].totals, a=totals[k+'3'], b=totals[k+'1'];
        return `<b>${k==='A'?'Baseline':'Early graph'}</b> · Three drafts → one draft. Coverage ${a.both}/48 → ${b.both}/48. Full support ${a.supported}/${a.sentences} → ${b.supported}/${b.sentences} sentences.`;
      }).join('<br>'),
      next:'Both comparisons reuse the same 12 W17 questions. After rerunning the later steps, 23 of 24 three-draft answers differed from W17 in wording, sentence order or cited excerpt IDs. Compare draft counts within this replay. Logical tokens include shared work, so elapsed time here cannot predict production speed.'
    },
    ...Object.fromEntries(Object.entries(D.rounds).filter(([,v])=>v.kind==='component').map(([k,v])=>[k,{
      label:v.label, title:v.title,
      design:v.design+' P also reads a middle dot in a percentage as a decimal point. All four methods start from identical claims and citations within this panel.',
      verdict:Object.keys(v.arms).map(a=>{
        const t=v.totals[a];
        return `<b>${a}</b> · ${t.both}/${v.facts} targets credited · ${t.grounded}/${v.facts} also grounded`;
      }).join('<br>'),
      next:'W19B tests the revised verifier on different papers. Compare methods within one panel. These checks isolate verification and leave retrieval, writing and synthesis untested. The competition configuration stays unchanged. W19 adds one optional independent citation check. The W17 and W18 forms remain unchanged.'
    }]))
  };
  const w = Object.hasOwn(chronology,id) ? (D.rounds[id].kind==='component' ? id : Number(id)) : '19';
  const source = 'docs/results/w'+String(w).toLowerCase();
  const spec = chronology[w], data = D.rounds[w];
  const delta = n => n > 0 ? '+' + n : String(n);
  const ratio = (n, d) => d ? n + '/' + d : '—';
  const caseButton = (q, arm, text) => typeof window.openRoundCase === 'function'
    ? `<button type="button" class="chip" data-round-case="${w}/${q}/${arm}">${E(text)} ↗</button>` : '';
  const nav = map(Object.entries(chronology), ([key, t]) =>
    `<a href="#rounds/${key}" ${key===String(w)?'aria-current="page"':''}><span>W${key}</span>${t.label}</a>`);
  const context = data.kind==='component' ? 'Verification only · 6 questions · 12 targets' : w===15 ? '18 reused questions · additions only' : data.n+(w===18?' reused W17 questions · ':' new questions · ')+data.facts+' targets';
  const shortcuts = (spec.cases||[]).map(c=>caseButton(...c)).join('');
  return `<div class="rounds">
    <div class="kicker eyeline">Experiment archive · W12–W19B</div>
    <div class="rounds-nav" role="navigation" aria-label="Experiment cohorts">${nav}</div>
    <div class="rounds-title">
      <div class="topline">${tag('W'+w,'on')}${tag(context)}${tag('Default unchanged','warn')} ${go('notebook/'+w,'Open W'+w+' notebook →')}</div>
      <h1>${spec.title}</h1><p>${spec.design}</p>
    </div>
    <div class="grid2 equal">
      ${note('Observed result',spec.verdict)}
      ${note('Decision and limits',spec.next,'cool')}
    </div>
    ${shortcuts ? `<div class="chips mt">${shortcuts}</div>` : ''}
    ${data.kind==='component' ? verification() : w===15 ? replay() : fresh()}
    <section class="card">
      <h3>Reading the archive</h3>
      <p>End-to-end cohorts have four provisional targets per question. W19 and W19B each use two. Compare methods within the same cohort. W15 reused W14 and W18 reused W17 for development replays. Two masked AI readers from the same model family must agree to credit a target. A separate Qwen3 screen checks each sentence against its own excerpts. Clinical review is pending. These pilot results cannot establish an official competition score.</p>
      <p class="hint">Archived inputs · ${file(source+'/summary.json')} · ${file(data.kind==='component'?source+'/notebook.json':w===15?'docs/results/w15/paired.csv':'eval/w'+(w===18?17:w)+'_extension_gold.jsonl')} · ${file(source+'-protocol.md')}</p>
    </section>
  </div>`;

  function verification() {
    const names=Object.keys(data.arms);
    const headers=['Verifier','Coverage','Grounded','Full support','Overreach','Empty','Rereads','Tokens'];
    const scores=names.map(k=>{
      const t=data.totals[k];
      const values=[`<span class="rounds-name">${tag(k)} ${E(data.arms[k])}</span>`,
        ratio(t.both,data.facts), ratio(t.grounded,data.facts), ratio(t.supported,t.sentences),
        t.overreach,t.empty,t.readbacks,N(t.tokens)];
      return '<tr>'+map(values,(value,i)=>`<td data-label="${headers[i]}">${value}</td>`)+'</tr>';
    });
    const actions=names.map(k=>{
      const t=data.totals[k];
      return [k,ratio(t.usable_descriptors,t.study_descriptors),t.identity,t.narrow,t.omit];
    });
    const questions=map(data.rows,(q,i)=>{
      const title=`<span class="id">Q${i+1}</span><span>${E(q.question)}</span>
        <span class="rounds-trace">${map(names,k=>tag(k+' '+q[k].both+'/2'))}</span>`;
      const targets=map(q.targets,(t,j)=>{
        const marks=map(names,k=>{
          const hit=q[k].credited.includes((i+1)+'.'+(j+1));
          return tag(k+(hit?' · credited':' · missed'),hit?'on':'');
        });
        return `<div class="rounds-target"><div class="topline">${marks}</div><p><strong>T${j+1}</strong> ${E(t)}</p></div>`;
      });
      const links=map(names,k=>`<div class="rounds-line">
        ${caseButton(i+1,k,'Review '+k)} ${go('library/'+q.qid+'/'+data.panel+'-F-'+k,'Input → '+k+' with citations')}
        ${tag(q[k].sentences?ratio(q[k].supported,q[k].sentences)+' full':'Empty output')}
        ${tag(N(q[k].readbacks)+' rereads')} ${tag(N(q[k].tokens)+' tokens')}</div>`);
      return detail(title,links+targets);
    });
    return `<section class="pane">
      ${heading('Four verifiers on the same input','Read down the table to see what changed at each step. Each method retains the preceding changes.')}
      <div class="scroll tableline"><table class="rounds-table">
        <thead><tr>${map(headers,h=>`<th scope="col">${h}</th>`)}</tr></thead><tbody>${scores.join('')}</tbody></table></div>
      <p class="hint">Coverage counts targets credited by both AI readers. Grounded adds a check for full citation support. Full support counts sentences, so empty outputs contribute no sentences. Overreach counts flagged sentences. Token and reread counts cover verification alone.</p>
      ${heading('What happened to the input claims?','Each method starts from twelve claims. The descriptor check counts usable study descriptions out of attempts. A dash means no attempts. Identity counts successful replacements.')}
      ${table(['Verifier','Usable descriptions','Identity','Narrowed','Omitted'],actions)}
      <p class="hint">Open the final entry in this panel’s notebook to replay W16 Q6. This historical check is excluded from the scores.</p>
    </section>
    <section>${heading('Trace a claim through verification','Choose a question. Review opens the scored notebook. The citation links compare the fixed input with one output in the unscored library.')}
      <div class="rounds-questions">${questions}</div>
    </section>`;
  }

  function fresh() {
    const arms = Object.keys(spec.arms);
    const [first, second] = (arg||'').split('-');
    const arm = arms.includes(first) ? first : spec.pick;
    const paired = w===18 ? arm[0]+(arm[1]==='1'?'3':'1') : arm==='A' ? spec.pick : 'A';
    const base = arms.includes(second) && second!==arm ? second : paired;
    const counts = t => w<15 ? t.hits : t.both;
    const conflict = w<15;
    const headers = ['Method','Coverage','Full support',...(w>=14?['Cross-paper full']:[]),
      ...(conflict?['Conflict TP / FP / FN','F1']:['Split votes']), 'Empty', 'Tokens'];
    const scoreRows = arms.map(k=>{
      const t = data.totals[k], selected = k===arm||k===base;
      const full = ratio(t.supported,t.sentences);
      const cells = [
        `<span class="rounds-name">${tag(k,k===arm?'on':k===base?'blue':'')} ${spec.arms[k]}</span>`,
        ratio(counts(t),data.facts),
        `${full}<small>${pct(t.supported,t.sentences)}</small>`,
        ...(w>=14?[ratio(t.multi_supported,t.multi_sentences)]:[]),
        ...(conflict?[[t.tp,t.fp,t.fn].join(' / '),dec(2*t.tp/(2*t.tp+t.fp+t.fn))]:[t.split]),
        data.rows.filter(q=>!q[k].sentences).length,
        N(t.tokens)
      ].map((v,i)=>`<td data-label="${headers[i]}">${v}</td>`).join('');
      return '<tr'+(selected?' class="rounds-picked"':'')+'>'+cells+'</tr>';
    });
    const caption = conflict
      ? 'The nine disagreement cases and nine controls deliberately enrich this sample. TP / FP / FN count correct, incorrect and missed comparisons. A wrong comparison on a positive can count as both incorrect and missed. F1 summarizes these local labels.'
      : 'Split votes count targets credited by only one reader. Cross-paper support covers sentences citing multiple reports. It cannot establish conflict accuracy.';
    const left = data.totals[base], right = data.totals[arm];
    const pair = data.pairs[arm+'-'+base] || data.pairs[base+'-'+arm];
    const p = pair?.sign_p ?? pair?.p;
    const support = t=>100*t.supported/t.sentences;
    const change = (v,digits=1)=>(v>0?'+':'')+v.toFixed(digits);
    const questions = data.rows.map((q,i)=>{
      const a=q[base], b=q[arm];
      return {q, i, a, b, gained:b.credit.filter(x=>!a.credit.includes(x)), lost:a.credit.filter(x=>!b.credit.includes(x))};
    });
    const scores = questions.map(t=>Math.sign(t.gained.length-t.lost.length));
    const outcomes = [1,0,-1].map(k=>scores.filter(n=>n===k).length);
    const options = key=>map(arms,k=>`<option value="${k}" ${k===key?'selected':''}>${k} · ${spec.arms[k]}</option>`);
    const choose = `<div class="rounds-fields" data-round="${w}">
      <label>Reference<select data-reference>${options(base)}</select></label>
      <span aria-hidden="true">→</span>
      <label>Comparison<select data-comparison>${options(arm)}</select></label>
    </div>`;
    const draftPairs = w===18 ? `<div class="chips mb">${chip('rounds/18/A1-A3','Baseline · three → one',base==='A3'&&arm==='A1')}${chip('rounds/18/R1-R3','Early graph · three → one',base==='R3'&&arm==='R1')}</div>
      ${base[0]!==arm[0]?note('Across families','The graph and its instructions also differ. Choose a within-family pair to isolate draft count.','cool'):''}` : '';
    const deltas = [
      [delta(counts(right)-counts(left))+' targets',sum(questions,t=>t.gained.length)+' gained · '+sum(questions,t=>t.lost.length)+' lost'],
      [change(support(right)-support(left))+' pp','Full support · percentage points'],
      [change((right.tokens/left.tokens-1)*100)+'%',w===18?'Logical tokens':'Generation tokens'],
      [outcomes.join(' / '),'Question wins / ties / losses']
    ];
    function paths() {
      if(w!==18 || !pair?.deep || !pair?.narrow)return '';
      const routes = [pair.deep,pair.narrow];
      const counts = (r,k) => ratio(r[k]||0,r.n);
      const steps = [
        ['Active draft','draft'],['Protected citations','citation_set'],['Expanded queries','leads'],
        ['Evidence window','window'],['Writer excerpts','writer_spans'],['Writer proposal','proposal'],
        ['Verified draft claims','draft_verified'],['Verified proposal claims','proposal_verified'],
        ['Report selection','papers'],['Merge candidates','options'],['Merged answer','merged'],['Final answer','final']
      ];
      const extra = sum(routes,r=>r.extra_tokens||0);
      return detail('Which parts of the answer process changed?',
        `<p>Each row counts questions where the two paths differed at that step. The deep route reads selected papers again. The narrow route writes directly from the updated evidence window. The same question can change at several steps.</p>
        ${table(['Step','Deep route','Narrow route'],steps.map(([name,k])=>[name,...routes.map(r=>counts(r,k+'_changed'))]))}
        <p>The two extra early drafts used ${N(extra)} tokens. Later steps can cost more or less depending on the draft. The scorecard includes both early and later costs.</p>`,true);
    }
    const bars = map([base,arm],k=>{
      const t=data.totals[k];
      const bar = (n,d)=>`<span class="rounds-bar"><span><i style="width:${pct(n,d)}"></i></span>${n}/${d}</span>`;
      return `<div><b>${k}</b>${bar(counts(t),data.facts)}${bar(t.supported,t.sentences)}</div>`;
    });
    return `<section class="pane">
      <div class="headrow"><h2>Compare two methods</h2>${choose}</div>
      ${draftPairs}
      <div class="rounds-bars"><div><b></b><span>Target coverage</span><span>Full sentence support</span></div>${bars}</div>
      ${stats(deltas)}
      <p class="hint">${p!=null?'Two-sided paired sign test for coverage, p = '+dec(p)+'. ':''}Every question counts toward coverage. Empty answers contribute no sentences to the support rate. Shared computation is charged to each method.</p>
      <div class="scroll tableline"><table class="rounds-table">
        <thead><tr>${map(headers,x=>`<th scope="col">${x}</th>`)}</tr></thead><tbody>${scoreRows.join('')}</tbody></table></div>
      <p class="hint">${caption}</p>
      ${paths()}
      ${w===17 ? detail('How much of the W17 gain survives an extra support check?',`<p>Require each reader to identify at least one sufficient sentence group whose sentences all received full support. Across these 48 targets, the stricter count is ${left.grounded} for ${base} and ${right.grounded} for ${arm}.</p><p>Across initial and repeated writing, question maps retained 23 of 77 proposed links. The report stage kept 42 of 102. The logs recorded the number of rejections without individual reasons. In the four questions that gained credit for R over A, none of the first retained links identified a newly credited target.</p>`) : ''}
    </section>
    <section>${heading('Where the answers changed','Select any question to see which targets earned both votes. Each reference passage is a starting point. An equivalent source can also support an answer.')}
      <div class="rounds-questions">${map(questions,question)}</div>
    </section>`;

    function question({q,i,a,b,gained,lost}) {
      const summary = `<span class="id">Q${i+1}</span><span>${E(q.question)}</span>
        <span class="rounds-trace">${tag(base+' '+a.credit.length+'/4','blue')} → ${tag(arm+' '+b.credit.length+'/4','on')}
        ${gained.length?tag('+'+gained.length,'on'):''}${lost.length?tag('−'+lost.length,'warn'):''}</span>`;
      const trace = [[base,a],[arm,b]].map(([k,t])=>
        `<div class="rounds-line"><b>${k} · ${spec.arms[k]}</b>${tag(t.sentences?ratio(t.full,t.sentences)+' full':'Empty answer',t.sentences?'':'warn')}
          ${conflict ? tag('Conflict · '+({hit:'correct',wrong:'incorrect',none:'none claimed'}[t.relation])):''}${tag(N(t.tokens)+' tokens')}
          ${caseButton(i+1,k,'Inspect '+k+' → Q'+(i+1))}</div>`).join('');
      const targets = map(q.targets,(t,j)=>{
        const mark=(s,k)=>tag(k+(s.credit.includes(j+1)?' · credited':' · missed'),s.credit.includes(j+1)?'on':'');
        return `<div class="rounds-target"><div class="topline">${mark(a,base)}${mark(b,arm)}</div><p><strong>T${j+1}</strong> ${E(t.text)}</p>
          ${detail('Reference excerpt · PMID '+E(t.pmid),`<blockquote>${E(t.quote)}</blockquote>${pub(t.pmid)}`)}</div>`;
      });
      const answers = w===18 ? go('library/W17_EXT_'+String(i+1).padStart(2,'0')+'/W18-'+base+'-'+arm,
        'Compare '+base+' and '+arm+' in Q&amp;A →') : '';
      return detail(summary,trace+answers+(conflict?note(q.positive?'Reference disagreement':'Reference control',E(q.reason),'cool'):'')+targets);
    }
  }

  function replay() {
    const bases=['A','B2','C1'];
    const [requested, pass] = (arg||'').split('-');
    const base = bases.includes(requested) ? requested : 'A';
    const stage = pass==='linked' ? 'linked' : 'confirmed';
    const names={check:'Recheck only',write:'Rewrite only',rule:'Rule',model:'Model'};
    const rows = data.totals.filter(t=>t.base===base && t.stage===stage);
    const bySelector = k=>data.rows[[base,stage,k].join('-')];
    const link=(k,s,text,on)=>chip('rounds/15/'+k+'-'+s,text,on);
    const controls=`<div class="chips">${map(bases,k=>link(k,stage,'W14 '+k+' · '+D.rounds[14].totals[k].hits+'/72',base===k))}</div>
      <div class="chips">${map(['linked','confirmed'],s=>link(base,s,s==='linked'?'Before confirmation':'After confirmation',stage===s))}</div>`;
    const counts=rows.map(r=>[names[r.selector], '+'+r.gain, r.changed+'/'+r.n, ratio(r.full,r.added),ratio(r.useful,r.added),r.outside,r.unsupported,N(r.tokens)]);
    const ids=Array.from({length:data.n},(_,j)=>j+1).filter(i=>rows.some(r=>bySelector(r.selector)[i].changed));
    const cases=map(ids,i=>{
      const q=D.rounds[14].rows[i-1];
      const outcomes=rows.map(r=>{
        const t=bySelector(r.selector)[i];
        const action={STOP:'Stop',REWRITE:'Rewrite',RECHECK_VERIFIER:'Recheck'}[t.action];
        return [names[r.selector],action,t.targets.map(x=>'T'+x).join(', ')||'—',ratio(t.full,t.added),N(t.tokens)];
      });
      return detail('Q'+i+' · '+E(q.question), caseButton(i,base,'Inspect W14 '+base+' · Q'+i)+table(['Policy','Action','New targets','Full / added','Extra tokens'],outcomes)+
        map(q.targets,(t,j)=>`<p><b>T${j+1}</b> ${E(t.text)}</p>`));
    });
    return `<section class="pane">
      ${heading('Which additions survive confirmation?','Choose a W14 starting point and a verification stage. Each policy can stop, or take one action from its menu.')}
      ${controls}
      <div class="mt">${table(['Policy','New targets','Changed answers','Full / added','Useful / added','Outside scope','Unsupported','Extra tokens'],counts)}</div>
      <p class="hint">Only additions are graded here. Full support comes from the independent sentence check. The two readers judged usefulness and unsupported qualifiers separately. A dash indicates no added sentences.</p>
    </section>
    <section>${heading('Questions with additions','At least one policy changed each answer shown. All 18 attempts per policy count toward the token totals.')}
      ${cases}
    </section>`;
  }
}

document.addEventListener('change', e=>{
  const controls = e.target.closest('.rounds-fields');
  if(!controls)return;
  const which = e.target.matches('[data-reference]') ? '[data-reference]' : '[data-comparison]';
  const ref = controls.querySelector('[data-reference]'), test = controls.querySelector('[data-comparison]');
  if(ref.value===test.value){
    const other = e.target===ref ? test : ref;
    other.value=e.target.querySelector('option[selected]').value;
  }
  const before=controls.getBoundingClientRect().top;
  jump('#rounds/'+controls.dataset.round+'/'+test.value+'-'+ref.value);
  const next=$('.rounds-fields');
  window.scrollBy(0,next.getBoundingClientRect().top-before);
  next.querySelector(which).focus({preventScroll:true});
});

document.addEventListener('click', e=>{
  const button=e.target.closest('[data-round-case]');
  if(!button)return;
  const [w,q,a]=button.dataset.roundCase.split('/');
  window.openRoundCase(w,+q,a);
});
