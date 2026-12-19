function binding(id=a){
 const graph=last('binding_graph',id),base=get('A').final,letters=new Map();
 const records=[];
 if(!graph)return records;
 for(const [i,r] of base.entries()){
  const ps=uniq(r.spans.map(k=>data.spans[k]?.[0]));
  if(ps.length!==1)continue;
  const p=ps[0],fid='F'+(i+1);
  if(!letters.has(p))letters.set(p,'P'+(letters.size+1));
  const proposals=(last('binding_write',id)?.response?.edits||[]).filter(x=>x.finding===fid);
  const gaps=(last('binding_coverage',id)?.response?.gaps||[]).filter(x=>x.finding===fid);
  const decision=all('binding_decision',id).find(e=>e.finding===fid);
  const before=decision&&get(id).events[decision.n-2],check=before?.stage==='binding_check'?before:null;
  const lines=(proposals[0]?.evidence||[]).map(l=>graph.spans[l]);
  const crossed=lines.some(k=>k&&data.spans[k]?.[0]!==p);
  records.push({i:i+1,r,p,paper:letters.get(p),fid,proposals,gaps,decision,check,lines,crossed,after:get(id).final[i],
    cited:graph.links.filter(l=>l[0]===fid).map(l=>[l[1],l[2],graph.spans[l[2]]])});
 }
 return records;
}
function graphic(){
 const items=binding(),special=w===16&&q===6;
 if(!items.length)return note('没有可单篇编辑的结论。');
 const pick=items.find(r=>r.i===finding)||items[0];
 const fig=items.map(x=>{
  const {i,r,p,paper,fid,decision,crossed}=x;
  const subtitle=special?['成人 III 期','欧洲、加拿大、美国'][p==='21288078'?0:1]:p;
  const line=special?['','改良意向治疗 · 88.2% / 85.8%','按方案分析 · 92.1% / 89.8%','改良意向治疗 · 87.7% / 86.8%','按方案分析 · 91.7% / 90.6%'][i]:r.text.slice(0,73)+(r.text.length>73?'…':'');
  const result=decision?.accepted?'通过并补写':decision?'未采纳':'原句保留';
  const detail=crossed?'指向另一篇论文':decision?.flags?.includes('invalid_text')?'插入规则未通过':decision?.flags?.includes('rate_outside_result')?'百分比规则拦截':decision?.accepted?'同文支持':!x.proposals.length?'无修改建议':'检查未通过';
  const btn=(s,d,c='')=>`<button class="${c}" data-fid="${i}" aria-pressed="${x===pick}">${esc(s)}<small>${esc(d)}</small></button>`;
  return `<div class="binding ${x===pick?'current':''}">${btn(paper+' · '+(data.docs[p]?.[1]||'年份未知'),subtitle)}<span class="a">→</span>${btn(fid,line)}<span class="a">${crossed?'↗':'→'}</span>${btn(result,detail,decision?(decision.accepted?'ok':'fail'):'')}</div>`;
 }).join('');
 const x=pick;
 const src=x.cited.map(([role,l,s])=>[tag(l),esc(roleNames[role]||role),fold(esc(s),source(s))]);
 const g=x.gaps.map(y=>en(y.missing)).join('')||note(a==='D'?'本轮清单没有提到这条结论。':'本组没有独立的缺口清单。');
 const proposal=x.proposals.map((y,i)=>`<div class="section">${i===0?'':tag('同句的后续建议未执行')}${en(y.phrase)}${note((y.placement==='after'?'插入点　'+esc(y.anchor):'插入句首')+' · '+esc(y.evidence.join(' / ')))}</div>`).join('')||note('未提出补写。');
 const xnote=special&&a==='D'&&x.i===2?tip('F2 仍来自第一篇论文','F1 与 F2 分析的是同一项试验，只是纳入统计的人群不同。Planner 给 F2 指定了 2012 年，Writer 随即引用第二篇的 L24、L23。规则在发现年份时已经停止，跨论文归属检查还没执行。',true):'';
 return `<div class="flowhead"><span>Study · 来源</span><i></i><span>Finding · 结论</span><i></i><span>Decision · 最终取舍</span></div>
 ${fig}${note('点击任意一行查看详情。P 是论文，F 按进入本轮时的句序编号，L 是原文行。跨论文句保持不变。')}
 <div class="section box" id="selectedFinding"><div class="mhead"><h3>${x.fid} · ${x.paper}　${esc(x.p)}</h3><span>${evtag(last('binding_graph'))} ${evtag(x.decision)}</span></div>
 ${xnote}<h4>进入本轮的原句</h4>${rowView(x.r)}${fold('展开它在图中的证据关系',tbl(['行','关系','原文'],src))}
 <div class="columns" style="margin-top:12px"><div><h4>Gap Planner · 要补什么</h4>${g}</div><div><h4>Writer · 实际补写</h4>${proposal}</div></div>
 ${x.lines.map((l,i)=>fold(tag(x.proposals[0].evidence[i])+' '+esc(l||'未知行')+' '+(l&&data.spans[l]?.[0]!==x.p?tag('其他论文','no'):''),source(l))).join('')}
 <h4 style="margin-top:14px">Edit Verifier · 为什么保留或拒绝</h4>
 ${x.decision?verdict(x.decision):note('该句无修改进入核验。')}
 ${x.check?eventBox(x.check):x.decision?note('记录中没有本次修改的模型复核。'):''}
 ${rowView(x.after,tag('本组最终 S'+x.i,'neutral'))}
 ${special?fold('C 与 D 的实际输出', ['C','D'].map(k=>rowView(get(k).final[x.i-1],tag(k+' · '+variants[w][k]))).join(''),true):''}</div>`;
}
function whyFinal(r,i,id){
 const v=get(id), events=v.events, details=[];
 function labelEvent(e,more=''){return (id===a?evtag(e):tag('#'+e.n))+' '+tag(e.stage)+' '+tag(who(e))+' '+more}
 const checks=events.filter(e=>(['study_check','report_check','check_sentence'].includes(e.stage)&&match(e.candidate,r))||(e.stage==='reconsider_verdict'&&match(e.row,r)));
 for(const e of checks)details.push(labelEvent(e,verdict(e)));
 const accepted=all('binding_decision',id).find(e=>e.accepted&&e.finding==='F'+(i+1));
 if(accepted){
  const check=events[accepted.n-2];
  details.push(labelEvent(accepted,verdict(accepted)));
  if(check?.stage==='binding_check')details.push(labelEvent(check,verdict(check)));
 }
 const merge=last('scope_merge',id);
 if(match(merge?.relation,r)){
  const check=last('contrast_check',id);if(check)details.push(labelEvent(check,verdict(check)));
 }
 const di=all('dependency_decision',id).find(e=>match(get('R').final[e.index-1],r));
 if(di)details.push(labelEvent(di,verdict(di))+fold('核对各侧及共同推论',pre(di.findings)));
 const ident=Object.entries(last('scope_pool',id)?.candidates||{}).filter(([k,c])=>match(c,r)).map(([k])=>k);
 const latest=last('study_merge',id)||last('report_merge',id);
 const where=accepted?'末轮补写':match(merge?.relation,r)?'跨文对比句':latest?.answer?.some(c=>match(c,r))?'上一轮合并已选入':ident.length?'候选池重新纳入':checks.some(e=>e.stage==='reconsider_verdict')?'复核补回':'沿用句子';
 return `<div class="note">来源　${where}　${esc(ident.join(' / '))}</div>`+
  (details.length?fold('生成期相同文本和引文的核验记录 · '+details.length,details.map(t=>'<div class="explain">'+t+'</div>').join('')+note('显示与终句相同的候选或已记录的最终决策。相同候选可有多次尝试。'),r.support!=='full'):note('未找到与终句及引文完全匹配的单句核验记录。不能把缺记录算作通过。'));
}
function finalPane(id=a,compact=false){
 const v=get(id);
 if(!v.final.length)return tip('最终没有留下句子','没有句子可以检查，引文支持率无分母。四个目标仍参加覆盖评分。'+(w===17&&q===5?go('查看最后的范围复核','recheck',id):''),true);
 return v.final.map((r,i)=>{
  const full=r.support==='full',keys=Object.keys(r.contributes);
  const facts=v.groups.flatMap((list,j)=>list.some(groups=>groups.some(group=>group.includes(i+1)))?['T'+(j+1)]:[]);
  const meta=`<div class="row">${tag('S'+(i+1),'neutral')}${tag(full?'完整支持':r.support==='partial'?'部分支持':'未获支持',full?'yes':'no')}${r.overreach?tag('推断过度','no'):''}${tag(keys.length+' 篇 · '+r.spans.length+' 行')}${facts.length?tag('评审引用 '+facts.join(' / ')):''}</div>`;
  const reason=`<div class="explain ${full?'':'orange'}"><b>Qwen3 · 独立引文检查</b><p lang="en">${esc(r.reason)}</p></div>`;
  const citations=fold('本句的全部引文 · '+r.spans.length+' 行',keys.map((k,j)=>tag('r'+(j+1)+' · '+k+' · '+(r.contributes[k]?'提供支持':'未贡献'))+r.spans.filter(s=>data.spans[s][0]===k).map(s=>source(s)).join('')).join(''));
  const review=reason+citations+whyFinal(r,i,id);
  return `<div class="card" data-sentence="${i+1}">${meta}${en(r.text)}${compact?fold('查看支持理由、原文与生成记录',review):review}</div>`;
 }).join('');
}
function coveragePanel(id=a){
 const v=get(id),s=v.stats;
 const tick=b=>b===null?'—':b?tag('齐','yes'):tag('缺');
 const chart=tbl(['目标','初检有论文','首批片段','扩检片段','逐篇阅读','最终引用','双票计分'],v.groups.map((gs,j)=>[
  'T'+(j+1),s.in_first[j]?tag('有','yes'):tag('无'),tick(s.first[j]),tick(s.expanded?.[j]??null),tick(s.reader[j]),tick(s.cited[j]),showStatus(gs.filter(x=>x.length).length)]));
 const info=note('“齐”只表示该步出现了参考标注指定的全部原文行。替代文献或等义证据也可能得分。各列会重新选文，不能按单向淘汰理解。');
 const rows=data.targets.map((t,j)=>{
   const groups=v.groups[j],votes=groups.filter(gr=>gr.length).length;
   const voteList=groups.map((gs,p)=>{
    const links=gs.map(g=>g.map(i=>'S'+i).join(' + ')).join(' 或 ');
    return `<div class="box"><b>评审 ${p+1}</b>　${tag(gs.length?'认可':'未认可',gs.length?'yes':'no')}
      <p class="note">${links||'没有找到充分的句子组合'}</p>${fold('盲评原始说明',en(t.reasons[p])+note('原始说明可能涉及其他匿名版本。数字是盲评编号，已在上方换算为本组最终句序。'))}</div>`
   }).join('');
   const ids=uniq(groups.flat(2));
   return `<div class="card"><div class="row"><b>T${j+1} · 参考事实</b>${showStatus(votes)}<span class="fill"></span>${tag('PMID '+t.pmid)}</div>${en(t.text)}
   <div class="columns" style="margin-top:9px">${voteList}</div>
   ${ids.length?fold('评审依据的答案句 · '+ids.map(i=>'S'+i).join('、'),ids.map(i=>rowView(v.final[i-1],tag('S'+i))).join('')):''}
   ${fold('标注对应的原始证据',note(esc(t.lines.join(' · ')))+en(t.source))}</div>`;
 }).join('');
 return chart+info+rows+fold('匿名评审 ID 与句子原表',pre(data.blind));
}
function comparePane(){
 const left=get(other),right=get();
 const vote=gs=>gs.map(g=>g.length?'✓':'×').join('　');
 const tr=data.targets.map((t,j)=>{
 const gs=left.groups[j],gs2=right.groups[j],n=Number(gs2.every(x=>x.length))-Number(gs.every(x=>x.length));
 return [fold('T'+(j+1)+'　'+esc(t.text.slice(0,62))+'…',esc(t.text)),vote(gs),vote(gs2),tag(n>0?'新增':n<0?'丢失':'不变',n>0?'yes':n<0?'no':'')];
 });
 const col=id=>{
  const v=get(id),target=v.path.find(n=>n.code===cur);
  const lastRow=target?.ev.filter(e=>e.answer).at(-1);
  return `<div><h3>${id} · ${variants[w][id]}</h3>
   <p class="note">覆盖 ${count(v)}/4　支持 ${v.final.length?support(v)+'/'+v.final.length:'—'}</p>
   <div class="explain">${target?esc(nodeTextFor(target,id)):'本组没有这个模块。'}</div>
   ${target&&target.ev.length?fold('该步输出与原始事件', (lastRow?rowsView(lastRow.answer):'')+pre(target.ev.map(cleanEvent))):''}
   <h4 style="margin:14px 0 8px">最终答案</h4>${finalPane(id,true)}</div>`
 };
 return `<div class="toolbar"><label for="other">左侧对照</label><select id="other">${Object.keys(data.arms).filter(k=>k!==a).map(k=>`<option value="${k}" ${k===other?'selected':''}>${k} · ${variants[w][k]}</option>`).join('')}</select> → <b>${a} · ${variants[w][a]}</b></div>
 ${note('两个符号依次表示评审 1 和 2。两人都认可才计入覆盖。') }${tbl(['参考事实',other+' 评审',a+' 评审','变化'],tr)}
 <div class="columns">${col(other)}${col(a)}</div>`;
}
function nodeTextFor(node,id){
 if(node.code==='final')return '检查 '+get(id).final.length+' 句';
 if(node.code==='coverage')return '覆盖 '+count(get(id))+'/4';
 return nodeText(node,id);
}
function windowComparison(){
 const cells=['A','R'].map(arm=>{
  const rows=get(arm).final;
  const r=rows.at(-1);
  return '<div class="box"><h4>'+arm+' · S'+rows.length+'　'+tag(r.support,r.support==='full'?'yes':'no')+'</h4>'+en(r.text)+
   '<h4>Qwen3 · 原始判词</h4>'+en(r.reason)+fold('本句直接引用的行',pre(r.spans))+'</div>';
 });
 return fold('评分疑点 · 两句的引文相同，为什么 Qwen 的判断不同？',
  '<p>两句都提到 12 小时，引文列表完全相同，都没有直接引用定义时间窗的 #a2。A 的判词质疑两个试验能否直接比较，R 的判词接受了比较。两句措辞也有差异，尚需人工裁决。</p>'+
  '<div class="columns">'+cells.join('')+'</div>'+
  '<h4>R 的另一句 S3 引用了这段方法</h4>'+source('36239644#a2')+
  note('覆盖评审可以结合 S3 与 S4。独立引文检查单看 S4，不能借用 S3 的出处。S4 的 full 是模型记录的结论，仍需复核。'),true);
}
function guide(){
 if(w===16&&q===6){
  if(cur==='graph')return tip('两篇论文，四条结果。先点 F2。','每篇论文分别报告了两种分析。F1、F2 都来自 2011 年的同一篇，F3、F4 都来自 2012 年的另一篇。'+(a==='D'?'D 的 Planner 把第二种分析误认成第二项研究。橙色表示补写没有进入答案。':a==='C'?'C 补回前三句的研究特征。第四句未改，评审结合第三句确定归属。':'当前展示候选与同文原文的对应关系。'));
  if(cur==='gaps')return tip('清单有四项，却只谈了 F1 和 F2','F2 与 F1 的论文代号都为 P1。模型仍把 F2 标为第二篇，F3 和 F4 则没有出现在缺口清单中。');
  if(cur==='gate'&&a==='D')return tip('先被年份规则拦下','两次修改都带有年份。插入规则先返回 invalid_text，后面的论文归属检查和模型复核没有执行。',true);
  if(['coverage','final'].includes(cur))return tip('C 得 4 条，A 和 D 都是 0 条','D 保留基线的四组数字，却没有补回它们各自的研究身份。C 第四句没改，两位评审用前一句判断归属。'+go('看 F2 的证据路径','graph','D'));
 }
 if(w!==17)return '';
 const early=['R','B'].includes(a);
 if(cur==='early')return tip('先把要回答的条件挂到具体原文行','研究身份和结果必须属于同一篇论文。引用同一篇仍可能把入组人群或实验条件配错。日志仅保留被过滤的数量，无法把每条失败归因给某一项规则。');
 if(q===8&&cur==='final'&&(a==='A'||early))return windowComparison();
 if(!early)return '';
 if(q===5)return tip('两条候选，一次过严的范围终审','2014 年的两句各答一项，范围检查却要求每句覆盖另一项。'+evbtn(164)+' 与 '+evbtn(165)+' 之后答案清空。'+evbtn(171)+' 和 '+evbtn(176)+' 初审尝试补回，两次终审 '+evbtn(177)+' '+evbtn(178)+' 再次否决。2018 年的句子更早被数值等规则筛掉。',true);
 if(q===3)return tip('指标还在，定义却丢了','Writer 曾写出 5% 阈值。'+evbtn(43)+' 查看新稿，'+evbtn(88)+' 舍弃 A6。逐篇重读后 '+evbtn(97)+' 把人群定义中的 5% 当作必须出现在结果行的比例。后来补回了 HR，没补全阈值。',true);
 if(q===8)return tip('同一组数字，关键是入组窗口和对照','两组都写了 46% 和 23%。回读 '+evbtn(62)+' 后，'+evbtn(64)+' 通过的新句同时引用 36239644#a2，明确了 12 小时和对照。'+evbtn(164)+' 将它选回。两位评审都用 S3 和 S4 给 T2 计分。');
 if(q===9)return tip('同一题新增两条，也丢了一条','T3、T4 的研究归属更明确，但 T1 缺少显著性与野生型对照。2012 年结果被拆在相邻两行，'+evbtn(68)+' 逐篇阅读未生成候选，因而没有失败候选可供同文修复。');
 if(q===10)return tip('对比句把两篇论文的结论并在一起','最后一句通过了内部检查 '+evbtn(143)+'。独立检查认为 ATP 结合驱动和毫秒级时间没有在这一句自己的引文中完整体现。可在本题其他句子下找到相关原文。',true);
 if(q===11)return tip('关键引文在核验过程中脱落','事件 '+evbtn(77)+' 锁定的三行里，17554338#a2 交代 Nanog 筛选。到 '+evbtn(79)+' 只剩 a4、a1，仍判支持。'+evbtn(176)+' 恢复了这条候选。最终 S2 被独立评审判为部分支持。',true);
 if(q===12)return tip('结论补齐，另一句仍有支持问题',evbtn(116)+' 将 PTBP1、动物模型和转化结果一起写出，独立评审认可 S1。跨文 S5 仍只获部分支持。');
 if(q===4)return tip('已有药效数字，入组要求更清楚',evbtn(33)+' 补足 BRCA1/2 条件。两位评审分别使用 S1+S2+S3、S1+S3，认可了 T1。');
 return '';
}
function renderStage(n){
 const k=n.code;let body='';
 if(k==='graph')body=graphic();
 else if(k==='early'||k==='latermap')body=readingMap(n.ev[0]);
 else if(k==='claim')body=claims(n.ev);
 else if(k==='final')body=finalPane();
 else if(k==='coverage')body=coveragePanel();
 else if(['plan','search','draft','expand','focus','memory','refresh','write'].includes(k))body=resultList(n);
 else body=synthesis(n.ev);
 return guide()+body;
}
boot().catch(fail);
