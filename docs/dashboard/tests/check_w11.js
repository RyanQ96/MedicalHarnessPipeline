()=>{
  const one=(s,root=document)=>root.querySelector(s),all=(s,root=document)=>[...root.querySelectorAll(s)];
  const {w11,w10}=JSON.parse(one('#data').textContent);
  const result={viewport:innerWidth,questions:0,targets:0,answers:0,citations:0,graphs:0,edges:0,claims:0,errors:[]};
  let where='W11';
  const test=(ok,message)=>{if(!ok&&result.errors.length<15)result.errors.push([where,message])};
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  const clean=s=>s.replace(/\r/g,'');
  const texts=(selector,root)=>all(selector,root).map(el=>el.textContent);
  const rows=cls=>all(cls+' tbody tr').map(row=>Array.from(row.cells,c=>c.textContent.trim()));
  const signed=n=>n>0?'+'+n:String(n).replace('-','−');
  const fits=()=>test(document.documentElement.scrollWidth<=innerWidth+1,'page overflow');
  const keys=[...'ABGD'];
  const hits=(group,k)=>group.flatMap(q=>q.arms[k].votes).filter(n=>n===2).length;
  function checkGraph(graph){
    const figure=one('.w11Graph');
    test(!!graph===!!figure,'graph presence');
    if(!graph)return;
    result.graphs++;
    const {title,identity,lines,edges,claims}=graph;
    test(one('h3',figure).textContent===clean(title),'report title');
    test(one('.w11Report p').textContent.includes(clean(identity)),'study identity');
    function trace(node,ids){
      one('summary',node).click();
      test(node.open,'expand evidence');
      test(same(texts('.paper .id',node),ids.map(clean)),'source IDs');
      test(same(texts('.paper p',node),ids.map(id=>clean(lines[id]))),'verbatim lines');
      for(const [i,id] of ids.entries()){
        const roles=edges.filter(edge=>edge.ids.includes(id)).map(edge=>clean(edge.role));
        test(same(texts('.tag',all('.paper',node)[i]),[...new Set(roles)]),'linked roles');
      }
      fits();
      one('summary',node).click();
    }
    trace(one('.w11Report details'),Object.keys(lines));
    const roles=all('.w11Roles details'),candidates=all('.w11Claims details');
    test(roles.length===edges.length&&candidates.length===claims.length,'node counts');
    for(const [i,edge] of edges.entries()){
      test(one('summary span',roles[i]).textContent===clean(edge.role),'role '+i);
      trace(roles[i],edge.ids);
      result.edges++;
    }
    for(const [i,claim] of claims.entries()){
      test(one('.w11Claim',candidates[i]).textContent===clean(claim.text),'candidate '+i);
      test(one('summary .tag',candidates[i]).textContent===clean(claim.status),'decision '+i);
      trace(candidates[i],claim.refs);
      result.claims++;
    }
  }
  try{
    one('[data-tab="w11"]').click();
    const {questions,primary,prompts=[],notes=[]}=w11;
    test(questions.length===24&&all('.w11Rail a').length===24,'question count');
    const summary=rows('.w11Results');
    test(summary.length===4,'arm count');
    for(const [i,key] of keys.entries()){
      const row=summary[i],arms=questions.map(q=>q.arms[key]);
      const total=field=>arms.reduce((s,a)=>s+a[field],0);
      const support=arms.every(a=>a.total!=null)&&total('total')?total('supported')+' / '+total('total'):'—';
      const tokens=arms.every(a=>a.tokens!=null)?total('tokens').toLocaleString('en-US'):'—';
      test(row[0].startsWith(key)&&row[1].includes(hits(questions,key)+' / 96'),'coverage '+key);
      test(row[4].includes(support)&&row[5].endsWith(tokens),'support and tokens '+key);
    }
    const report=one('.w11Notes').textContent;
    test(report.includes('p = '+primary.p)&&report.includes(primary.leave_one_out.map(signed).join(' and ')),'primary result');
    test(same(texts('.w11Notes li'),notes.map(clean)),'findings');
    for(const el of all('.studyOverview details'))el.open=true;
    test(same(texts('main pre'),prompts.map(p=>clean(p.text))),'prompts');
    for(const [selector,field,values] of [
      ['.studyGroups','kind',['clinical_named','clinical_open','basic_open']],
      ['.w11Sources','papers',[2,3]],
    ]){
      const groups=rows(selector);
      test(groups.length===values.length,'group count '+field);
      for(const [i,value] of values.entries()){
        const group=questions.filter(q=>q[field]===value);
        const totals=keys.map(k=>hits(group,k)+' / '+(4*group.length));
        if(field==='papers')test(groups[i][0]===value+' papers','source label');
        test(same(groups[i].slice(1),[String(group.length),...totals,signed(hits(group,'D')-hits(group,'A'))]),'group '+value);
      }
    }
    const comparisons=rows('.w11Pairs');
    for(const [i,[a,b]] of ['DA','BA','GB','DG','GA','DB'].entries()){
      const both=questions.map(q=>hits([q],a)-hits([q],b));
      const wtl=[1,0,-1].map(v=>both.filter(n=>Math.sign(n)===v).length).join(' / ');
      const gains=(x,y)=>questions.flatMap(q=>q.arms[x].votes.filter((v,j)=>v===2&&q.arms[y].votes[j]!==2)).length;
      test(same(comparisons[i],[a+' vs '+b,signed(hits(questions,a)-hits(questions,b)),gains(a,b)+' / '+gains(b,a),wtl]),'pair '+a+b);
    }
    fits();
    const coverage=rows('.w11Coverage');
    for(const [i,q] of questions.entries()){
      where='W11 Q'+(i+1);
      const totals=keys.map(k=>hits([q],k));
      test(same(coverage[i],['Q'+(i+1),String(q.papers),...totals.map(String),signed(totals[3]-totals[0])]),'coverage row');
      one('.w11Rail [href="#w11/'+(i+1)+'"]').click();
      test(one('#w11Question .question').textContent===clean(q.question),'question');
      test(texts('#w11Question .actionrow .tag').includes(q.papers+' source papers'),'source count');
      result.questions++;
      for(const [j,text] of q.targets.entries()){
        const row=all('.w11Target')[j];
        test(row.textContent.includes(clean(text))&&same(texts('.tags .tag',row),keys.map(k=>k+' · '+q.arms[k].votes[j])),'target '+j);
        result.targets++;
      }
      checkGraph(q.graph);
      for(const k of keys){
        const card=one('.w11Answer[data-arm="'+k+'"]'),arm=q.arms[k];
        if(!card.open)one('summary',card).click();
        test(card.open&&one('summary .tag',card).textContent===hits([q],k)+' / 4','answer '+k);
        const sentences=all('.sentences details',card);
        test(sentences.length===arm.answer.length,'sentence count '+k);
        for(const [j,sentence] of arm.answer.entries()){
          const item=sentences[j],summary=one('summary',item);
          summary.click();
          test(item.open&&summary.textContent.includes(clean(sentence.text)),'sentence '+k+'/'+j);
          test(same(texts('.paper p',item),sentence.refs.map(ref=>clean(arm.refs[ref].excerpt))),'excerpt '+k+'/'+j);
          result.citations+=sentence.refs.length;
        }
        result.answers++;
      }
      test(!one('main a[href^="javascript:"],main img,main script,main [onerror]'),'unsafe content');
      fits();
    }
    one('#w11Question .navpair a').click();
    test(one('.w11Rail .sel .rn').textContent==='Q23','previous question');
    if(w10){
      one('main a[href="#w10"]').click();
      test(!!one('#w10Question')&&!one('.w11Graph'),'previous study');
      one('[data-tab="w11"]').click();
      test(one('.w11Rail .sel .rn').textContent==='Q1','return to W11');
    }
  }catch(e){result.errors.push([where,e.message,e.stack.slice(0,200)])}
  return result;
}
