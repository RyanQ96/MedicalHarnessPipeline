()=>{
  const one=s=>document.querySelector(s),all=s=>Array.from(document.querySelectorAll(s));
  const data=JSON.parse(one('#data').textContent).w9;
  const result={viewport:innerWidth,questions:0,targets:0,answers:0,citations:0,errors:[]};
  let where='W9';
  const test=(ok,message)=>{if(!ok&&result.errors.length<15)result.errors.push([where,message])};
  const fits=()=>test(document.documentElement.scrollWidth<=innerWidth+1,'page overflow');
  const normalize=s=>s.replace(/\r/g,'');
  try{
    one('[data-tab="w9"]').click();
    const rows=all('.w9Results tbody tr');
    const keys=Array.from('ABRCD');
    test(rows.length===keys.length,'arm count');
    test(all('.w9Rail a').length===data.questions.length,'question links');
    const count=arm=>arm.votes.filter(v=>v===2).length;
    const votes=key=>data.questions.flatMap(q=>q.arms[key].votes);
    const base=votes('A');
    for(const [i,k] of keys.entries()){
      const v=votes(k),cells=rows[i].cells;
      test(cells[0].querySelector('b').textContent===k,'arm '+k);
      test(cells[1].textContent.includes(v.filter(n=>n===2).length+' / '+v.length),'coverage '+k);
      const gained=v.filter((n,j)=>n===2&&base[j]!==2).length;
      const lost=v.filter((n,j)=>n!==2&&base[j]===2).length;
      if(k!=='A')test(cells[2].textContent.includes(gained+' / '+lost),'gains and losses '+k);
      test(cells[3].textContent.endsWith(String(v.filter(n=>n===1).length)),'split '+k);
      const arms=data.questions.map(q=>q.arms[k]);
      const total=field=>arms.reduce((a,arm)=>a+arm[field],0);
      const support=arms.every(a=>a.total!=null)&&total('total')?total('supported')+' / '+total('total'):'—';
      test(cells[4].textContent.includes(support),'Qwen support '+k);
      const tokens=arms.every(a=>a.tokens!=null)?total('tokens').toLocaleString('en-US'):'—';
      test(cells[5].textContent.includes(tokens),'tokens '+k);
    }
    for(const [i,q] of data.questions.entries()){
      where='W9 Q'+(i+1);
      one('.w9Rail [href="#w9/'+(i+1)+'"]').click();
      test(one('#w9Question .question').textContent===normalize(q.question),'question mismatch');
      test(all('.w9Target').length===q.targets.length,'target count');
      result.questions++;
      for(const [j,t] of q.targets.entries()){
        const row=all('.w9Target')[j];
        test(row.textContent.includes(normalize(t)),'target '+j);
        test(Array.from(row.querySelectorAll('.tags .tag')).every((tag,index)=>{
          const k=keys[index];
          return tag.textContent===k+' · '+q.arms[k].votes[j];
        })&&row.querySelectorAll('.tags .tag').length===keys.length,'reader votes '+j);
        result.targets++;
      }
      if(q.diagnostic?.drafts.length){
        const container=one('.w9Draft');
        const draft=container.closest('details');
        draft.open=true;
        const cards=container.querySelectorAll('details');
        test(cards.length===q.diagnostic.drafts.length,'draft decisions');
        cards.forEach((card,j)=>{
          card.open=true;
          const d=q.diagnostic.drafts[j];
          test(card.textContent.includes(normalize(d.text))&&card.textContent.includes(d.action),'decision '+j);
          for(const source of Object.values(d.sources))test(card.textContent.includes(normalize(source)),'original source '+j);
        });
        fits();
      }
      for(const k of keys){
        const card=one('.w9Answer[data-arm="'+k+'"]'),arm=q.arms[k];
        if(!card.open)card.querySelector('summary').click();
        test(card.open&&card.querySelector('summary .tag').textContent===count(arm)+' / '+q.targets.length,'answer '+k);
        const sentences=card.querySelectorAll('.sentences details');
        test(sentences.length===arm.answer.length,'sentence count '+k);
        for(const [j,sentence] of arm.answer.entries()){
          const item=sentences[j],summary=item.querySelector('summary');
          summary.click();
          test(item.open&&summary.textContent.includes(normalize(sentence.text)),'sentence '+k+'/'+j);
          const papers=item.querySelectorAll('.paper');
          test(papers.length===sentence.refs.length,'citation count '+k+'/'+j);
          for(const [r,ref] of sentence.refs.entries()){
            test(papers[r].querySelector('p').textContent===normalize(arm.refs[ref].excerpt),'excerpt '+k+'/'+ref);
            result.citations++;
          }
        }
        result.answers++;
      }
      fits();
    }
    where='W9 prompts';
    test(!one('main a[href^="javascript:"]'),'unsafe link');
    for(const prompt of data.prompts||[]){
      test(all('main pre').some(el=>el.textContent===normalize(prompt.text)),'prompt '+prompt.name);
    }
    one('main a[href="#workflow/deep-synthesis"]').click();
    test(!!one('#prompts details'),'W6 writer link');
    one('[data-tab="w9"]').click();
    fits();
  }catch(e){result.errors.push([where,e.message,e.stack.slice(0,200)])}
  return result;
}
