()=>{
  const one=s=>document.querySelector(s),all=s=>Array.from(document.querySelectorAll(s));
  const {w10,w9}=JSON.parse(one('#data').textContent);
  const result={viewport:innerWidth,questions:0,targets:0,answers:0,citations:0,errors:[]};
  let where='W10';
  const test=(ok,message)=>{if(!ok&&result.errors.length<15)result.errors.push([where,message])};
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  const fits=()=>test(document.documentElement.scrollWidth<=innerWidth+1,'page overflow');
  const clean=s=>s.replace(/\r/g,'');
  const cells=row=>Array.from(row.cells,c=>c.textContent.trim());
  const signed=n=>n>0?'+'+n:String(n).replace('-','−');
  const count=votes=>votes.filter(v=>v===2).length;
  const keys=Array.from('AWBD');
  try{
    one('[data-tab="w10"]').click();
    const {questions,primary,prompts=[],notes=[]}=w10;
    const votes=(key,group=questions)=>group.flatMap(q=>q.arms[key].votes);
    const change=(key,base)=>{
      const a=votes(key),b=votes(base);
      const gained=a.filter((v,i)=>v===2&&b[i]!==2).length;
      const lost=b.filter((v,i)=>v===2&&a[i]!==2).length;
      return gained+' / '+lost;
    };
    const rows=all('.w10Results tbody tr');
    test(rows.length===keys.length,'arm count');
    for(const [i,key] of keys.entries()){
      const row=cells(rows[i]),v=votes(key),arms=questions.map(q=>q.arms[key]);
      const total=field=>arms.reduce((s,a)=>s+a[field],0);
      const support=arms.every(a=>a.total!=null)&&total('total')?total('supported')+' / '+total('total'):'—';
      const tokens=arms.every(a=>a.tokens!=null)?total('tokens').toLocaleString('en-US'):'—';
      test(row[0].startsWith(key)&&row[1].includes(count(v)+' / '+v.length),'coverage '+key);
      test(row[2].endsWith(key==='A'?'—':change(key,'A')),'gains and losses '+key);
      test(row[3].endsWith(String(v.filter(n=>n===1).length)),'split votes '+key);
      test(row[4].includes(support)&&row[5].endsWith(tokens),'Qwen or tokens '+key);
    }
    const report=one('.w10Notes').textContent;
    test(report.includes('p = '+primary.p)&&report.includes(primary.leave_one_out.map(signed).join(' and ')),'primary comparison');
    test(same(all('.w10Notes li').map(n=>n.textContent),notes.map(clean)),'findings');
    for(const el of all('main section.stack>details'))el.open=true;
    const pairRows=all('.w10Pairs tbody tr');
    const pairs=['DA','BA','DB','WA','DW'];
    test(pairRows.length===pairs.length,'pair count');
    for(const [i,[a,b]] of pairs.entries()){
      const sign=questions.map(q=>Math.sign(count(q.arms[a].votes)-count(q.arms[b].votes)));
      const wtl=[1,0,-1].map(n=>sign.filter(s=>s===n).length).join(' / ');
      test(same(cells(pairRows[i]),[a+' vs '+b,signed(count(votes(a))-count(votes(b))),change(a,b),wtl]),'pair '+a+b);
    }
    const groups=all('.studyGroups tbody tr');
    test(groups.length===3,'group count');
    for(const [i,kind] of ['clinical_named','clinical_open','basic_open'].entries()){
      const group=questions.filter(q=>q.kind===kind),n=group.length;
      const totals=keys.map(k=>count(votes(k,group))+' / '+votes(k,group).length);
      test(same(cells(groups[i]).slice(1),[String(n),...totals,signed(count(votes('D',group))-count(votes('A',group)))]),'group '+kind);
    }
    const coverage=all('.w10Coverage tbody tr');
    test(coverage.length===questions.length&&all('.w10Rail a').length===questions.length,'question count');
    test(same(all('main pre').map(p=>p.textContent),prompts.map(p=>clean(p.text))),'prompts');
    for(const el of all('main pre'))el.closest('details').open=true;
    fits();
    for(const [i,q] of questions.entries()){
      where='W10 Q'+(i+1);
      const totals=keys.map(k=>count(q.arms[k].votes));
      test(same(cells(coverage[i]),['Q'+(i+1),...totals.map(String),signed(totals[3]-totals[0])]),'coverage by question');
      one('.w10Rail [href="#w10/'+(i+1)+'"]').click();
      test(one('#w10Question .question').textContent===clean(q.question),'question text');
      test(!one('.w9Draft')&&all('.w10Target').length===q.targets.length,'target count');
      result.questions++;
      for(const [j,text] of q.targets.entries()){
        const row=all('.w10Target')[j];
        const tags=Array.from(row.querySelectorAll('.tags .tag'),el=>el.textContent);
        test(row.textContent.includes(clean(text))&&same(tags,keys.map(k=>k+' · '+q.arms[k].votes[j])),'target '+j);
        result.targets++;
      }
      for(const el of all('#w10Question details')){
        if(el.closest('.studyAnswer'))continue;
        el.open=true;
      }
      if(q.origins)for(const name of q.origins)test(one('#w10Question').textContent.includes(name),'sentence origin');
      for(const record of (w10.probes||[]).filter(v=>v.qid===q.id)){
        for(const run of Object.values(record.probes))for(const v of run.texts){
          test(one('#w10Question').textContent.includes(clean(v)),'masked question result');
        }
      }
      for(const k of keys){
        const card=one('.w10Answer[data-arm="'+k+'"]'),arm=q.arms[k];
        if(!card.open)card.querySelector('summary').click();
        test(card.open&&card.querySelector('summary .tag').textContent===count(arm.votes)+' / '+q.targets.length,'answer '+k);
        const sentences=card.querySelectorAll('.sentences details');
        test(sentences.length===arm.answer.length,'sentence count '+k);
        for(const [j,sentence] of arm.answer.entries()){
          const item=sentences[j],summary=item.querySelector('summary');
          summary.click();
          test(item.open&&summary.textContent.includes(clean(sentence.text)),'sentence '+k+'/'+j);
          const quotes=Array.from(item.querySelectorAll('.paper p'),p=>p.textContent);
          test(same(quotes,sentence.refs.map(ref=>clean(arm.refs[ref].excerpt))),'excerpt '+k+'/'+j);
          result.citations+=quotes.length;
        }
        result.answers++;
      }
      test(!one('main a[href^="javascript:"]'),'unsafe link');
      fits();
    }
    one('#w10Question .navpair a').click();
    test(one('.w10Rail .sel .rn').textContent==='Q11','previous question');
    if(w9){
      one('main a[href="#w9"]').click();
      test(!!one('#w9Question'),'archived study');
      one('[data-tab="w10"]').click();
      test(one('.w10Rail .sel .rn').textContent==='Q1','return to W10');
    }
  }catch(e){result.errors.push([where,e.message,e.stack.slice(0,200)])}
  return result;
}
