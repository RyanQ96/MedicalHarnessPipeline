const captions={16:[
 '两项糖尿病试验是否都证实心血管获益？区分优效和非劣效。','房颤首次节律治疗时，两项试验的复发终点是否一致？','达格列净在不同射血分数人群的效果如何？分别报告复合与单独终点。','比较两种糖尿病人群中基础胰岛素与低血糖的关系。','预防性抗生素对膀胱输尿管反流患儿有什么影响？',
 '两篇论文各有两种分析。比较两组药物的治愈率，以及每项分析是否达到非劣效。','比较三项研究中单剂 nirsevimab 对 RSV 住院的影响。','每月用药预防偏头痛时，各试验的头痛和用药结果如何？','在人类细胞中，表达端粒酶催化亚基对复制寿命有何影响？','两项小鼠研究对骨钙素缺失后的表型有何发现？','比较斑马鱼 Ascl1a 和 Sox2 实验中 Müller 胶质细胞的反应。','两篇论文对巨噬细胞在产热中的作用给出了什么证据？'],
 17:['比较两项癌症相关静脉血栓试验中的大出血风险。','前线移植对多发性骨髓瘤患者的无进展和总生存有何影响？','两种免疫治疗相对化疗的生存与安全性结果如何？注意 PD-L1 的人群定义。','三项卵巢癌试验中，哪些人接受了维持治疗，各自结果如何？',
 '分别给出两项研究 6 个月时的诊室和 24 小时动态收缩压差异。','比较两项 2018 年研究中感染性休克患者使用氢化可的松的生存结局。','比较不同人群中辅助地塞米松治疗的生存与安全性结果。','比较基底动脉闭塞的三项试验，特别核对各自的随机入组时间窗。','两项小鼠实验中，SIRT6 对不同性别的寿命和代谢有什么影响？','在 F1-ATPase 旋转过程中，哪些证据说明 ATP 何时结合、何时水解？','比较两项细胞重编程研究的筛选条件、种系传递和肿瘤观察。','抑制 PTBP1 后，星形胶质细胞是否会在活体小鼠中成为神经元？']};
const roleNames={identity:'研究身份',population:'人群 / 模型',comparator:'对照',treatment:'干预与对照',intervention:'干预',conditions:'实验条件',time:'时间',timing:'时间',definition:'终点定义',result:'结果',cited:'已引用',title:'标题',outcome:'终点'};
function article(k){const d=data.docs[k]||[];return `<div class="source"><b>${esc(k)}　${esc(d[1])}</b>　${esc(d[0]||'无题名记录')}</div>`}
function source(sid,extra=''){
 const [k,text,view]=data.spans[sid]||[],d=data.docs[k]||[];
 return `<div class="source"><b>${esc(extra)} ${esc(sid)}</b>　${esc(view)} · ${esc(d[1])}<div class="title">${esc(d[0])}</div><div class="en" lang="en">${esc(text||'该行未保存在此题的片段表中。')}</div></div>`;
}
const evidence=(ids=[],label='查看引文',open=false)=>ids?.length?fold(esc(label)+' · '+ids.length+' 行',ids.map(i=>source(i)).join(''),open):'';
const paperList=(ids=[],label='文献列表')=>ids?.length?fold(esc(label)+' · '+ids.length+' 篇',ids.map(i=>article(i)).join('')):'';
const rowView=(r,prefix='')=>!r?'':`<div class="section">${prefix}${en(r.text)}${evidence(r.spans,'该句引用的原文')}</div>`;
const rowsView=(rows=[],prefix='S')=>rows.length?rows.map((r,i)=>rowView(r,tag(prefix+(i+1)))).join(''):note('此步没有输出句子。');
const evtag=e=>e?evbtn(e.n):'';
const match=(x,y)=>x&&y&&x.text===y.text&&JSON.stringify(x.spans)===JSON.stringify(y.spans);
function flags(v){
 const s={invalid_text:'短语未通过插入规则',number:'数值不匹配',ci:'置信区间不匹配',unit:'单位不匹配',estimate_outside_result:'效应估计未在结果行中确认',rate_outside_result:'百分比未在结果行中确认',missing_or_foreign_link:'引文缺失或跨论文',qualifier_drift:'限定条件可能变化',negation_drift:'否定条件可能变化',unlinked_name:'名称没有出处',missing_result:'缺少结果证据',inequality:'不等式未匹配'};
 return (v||[]).map(k=>tag(s[k.split(':')[0]]||k,'no')+' '+esc(k)).join(' · ');
}
const act=x=>({accept:'接受',keep:'保留',narrow:'缩窄表述',omit:'舍弃',replace:'替换',repair:'修复',original:'原句',readback:'回读',supported:'支持',partial:'部分支持',unsupported:'不支持',insufficient:'证据不足',STOP:'停止',RECHECK_VERIFIER:'重新核验',unavailable:'不可用',inconclusive:'无法判定',scope:'可比性有限',mixed:'结果有分歧',agree:'一致',none:'未形成对比',unclear:'不明确',confirmed_attribution:'确认归属问题',confirmed_comparison:'确认比较问题'}[x]||x);
function verdict(e){
 const v=e.verdict||e.response||{};
 let x='';
 if(e.accepted!==undefined)x+=tag(e.accepted?'通过':e.usage?'模型未通过':'程序未通过',e.accepted?'yes':'no');
 if(e.valid!==undefined)x+=tag(e.valid?'修改有效':'修改无效',e.valid?'yes':'no');
 if(e.accept!==undefined)x+=tag(e.accept?'初审接受':'初审拒绝',e.accept?'yes':'no');
 if(v.supported!==undefined)x+=tag(v.supported?'模型支持':'模型不支持',v.supported?'yes':'no');
 if(v.compatible!==undefined)x+=tag(v.compatible?'范围终审通过':'范围终审拒绝',v.compatible?'yes':'no');
 if(v.status)x+=tag(act(v.status),v.status==='supported'?'yes':'no');
 if(e.action&&typeof e.action==='string')x+=tag(act(e.action),e.action==='omit'?'no':'');
 if(e.stage==='dependency_decision')x+=tag(e.removed?'移除':'保留')+tag(act(e.reason),e.reason==='supported'?'yes':'no');
 const f=flags(e.flags||v.flags),why=v.reason||v.issue||e.error;
 return x+(f?note(f):'')+(why?`<div class="explain" lang="en">${esc(why)}</div>`:'');
}
function eventBox(e){
 let text=evtag(e)+' '+tag(e.stage)+' '+tag(who(e))+' '+verdict(e);
 if(e.candidate?.text)text+=rowView(e.candidate);
 if(e.proposal)text+=en(e.proposal);
 if(e.stage==='locate_result'){
  if(e.response?.missing)text+=note('待补信息　'+esc(e.response.missing));
  text+=evidence(e.witness,'锁定的原文')+evidence(e.sources,'本次可见原文');
 }
 if(e.stage==='readback')for(const x of e.articles)text+=evidence(x.spans,'回读 '+x.key);
 if(e.stage==='claim_decision')text+=rowView(e.result);
 if(!e.candidate&&!e.result&&!e.proposal&&e.response&&!e.response.reason&&e.stage!=='locate_result')text+=pre(e.response);
 return '<div class="box section">'+text+'</div>';
}
function renderEvents(events){
 if(!events.length)return note('没有额外执行事件。请在“本步结果”查看离线评分或未触发原因。');
 return `<div class="toolbar"><input id="findEvent" aria-label="筛选事件" placeholder="按事件号、术语、句子 ID 或 PMID 筛选"></div>`+
  events.map(e=>fold(`<span class="num">#${e.n}</span> ${esc(e.stage)}　${esc(e.sentence_id||e.candidate_id||e.finding||e.key||'')} <small class="muted">${esc(who(e))}</small>`,pre(cleanEvent(e)),false,`class="rawEvent" id="ev${e.n}"`)).join('');
}
function promptPane(n){
 const keys=uniq(n.ev.filter(e=>e.usage).map(e=>e.stage));
 if(cur==='final')keys.push('support');
 return note('以下为冻结代码里的英文提示词模板。可选片段由条件触发。运行日志保留了结果和部分输入，没有保存每次请求的完整拼接文本。')+
 (keys.length?keys.map(k=>fold(esc(k)+' · '+(prompts[k]?.length||0)+' 个片段',(prompts[k]||[]).map(([name,s])=>'<h4>'+esc(name)+'</h4>'+pre(s)).join(''),keys.length<3)).join(''):note(cur==='coverage'?'两位评审只看匿名答案、目标与引用原文。每条都保留了评审的打分理由和句子组合。':'该步没有记录模型调用。程序决策见执行记录。'))
}
function selection(e){
 const papers=paperList(e.pool,'候选窗口');
 if(!e.acquired)return papers+evidence(e.spans,'选中片段')+evidence(e.retained_for_verification,'留给核验的旧片段');
 const size=get().stats.expanded_size;
 const tail=e.spans.slice(size);
 return papers+evidence(e.spans.slice(0,size),'扩检时选中的片段')+evidence(e.retained,'其中沿用的草稿引文')+
   (tail.length?note('历史日志还包含后来核验时追加的 '+tail.length+' 行。这里已将它们从扩检窗口中分离，执行记录仍保留原始日志。')+
     evidence(tail,'核验时才追加的引文'):'');
}
function resultList(node){
 let html='';
 if(node.code==='draft'){
  const count=k=>node.ev.filter(e=>e.stage===k).length;
  html=note(count('compose')+' 次生成 · '+count('w14_step')+' 条重写日志 · '+count('intervals')+' 次统计区间检查');
 }
 for(const e of node.ev){
  let body='';
  switch(e.stage){
  case 'plan':body=tbl(['待回答部分'],e.plan.facets.map(x=>[esc(x)]))+fold('检索词',pre(e.plan.queries),true)+note('年份下限　'+(e.plan.min_year||'未设置'));break;
  case 'retrieve':body=`<b>${esc(e.tag)}</b>　新增 ${e.new_docs} 篇，累计 ${e.total_docs} 篇。`+fold('本轮查询',pre(e.queries))+paperList((e.top||[]).map(r=>r[0]),'靠前的候选文献');break;
  case 'select':body=selection(e);break;
  case 'expand':body=tbl(['缺口','扩展检索词'],e.leads.map(r=>[esc(r.gap),esc(r.query)]));break;
  case 'route':body=tag(e.kind)+fold('查询',pre(e.queries));break;
  case 'focus_papers':body=paperList(e.keys,'选中的论文')+paperList(e.pool,'供选择的论文');break;
  case 'focus_core':body=paperList(e.keys,'核心论文');break;
  case 'writer_input':body=tag(e.findings+' 条结果')+tag(e.chars+' 字符')+evidence(e.spans,'写作输入')+evidence(e.pinned,'固定保留的片段')+fold('结构化关系',pre(e.memory));break;
  case 'result_memory':body=fold(esc(e.key)+' · '+e.results.length+' 条结果',pre(e.results)+evidence(e.sources));break;
  case 'compose':case 'focus_write':body=fold('这一版输出 · '+e.answer.length+' 句',rowsView(e.answer),node.ev.filter(x=>x.answer).at(-1)===e);break;
  case 'w14_step':body=tag('第 '+e.round+' 次重写日志')+tag(e.changed?'回答发生变化':'回答未变')+tag(e.new_docs+' 篇新增论文')+note('这条日志汇总上一次生成，没有再调用模型。');break;
  case 'intervals':body=fold('数值检查 · '+e.alerts.length+' 个标记',pre(e.alerts));break;
  default:body=pre(cleanEvent(e));
  }
  html+=`<div class="card"><div class="chips">${evtag(e)} ${tag(e.stage)} ${tag(who(e))}</div>${body||note('本步未保留新结果。')}</div>`
 }
 return html
}
function readingMap(e){
 if(!e)return '';
 const links=e.links||[];
 const seen=links.map((r,i)=>{
  const cols=Object.keys(r).filter(k=>k!=='request'&&k!=='result');
  return `<div class="card"><div class="row">${tag('Link '+(i+1),'neutral')} <strong>${esc(r.request)}</strong></div>
  <div class="binding"><button data-ev="${e.n}">Question<small>${esc(r.request)}</small></button><span class="a">→</span><button data-ev="${e.n}">Result<small>${esc(e.sources[r.result-1])}</small></button><span class="a">←</span><button data-ev="${e.n}">Conditions<small>${cols.map(k=>esc(roleNames[k]||k)).join(' · ')||'无额外条件'}</small></button></div>
  ${source(e.sources[r.result-1],'Result')}
  ${cols.map(k=>fold(esc(roleNames[k]||k)+' · '+esc(e.sources[r[k]-1]),source(e.sources[r[k]-1]))).join('')}</div>`;
 }).join('');
 return `<div class="section">${evtag(e)}　${tag('保留 '+links.length,'yes')} ${tag('过滤 '+e.rejected,e.rejected?'no':'')}
 ${note('原文行号和研究来源可核对；连边仅指引阅读，语义可能仍错。空图仍附带写作说明。')}
 ${seen}${evidence(e.sources,'构图使用的原文')}</div>`
}
function claims(ev){
 const decisions=ev.filter(e=>e.stage==='claim_decision'), snapshots=get().events.filter(e=>e.stage==='focus_write'||(e.stage==='compose'&&e.changes===undefined));
 const rows=decisions.map(e=>{
  const tries=ev.filter(t=>t.sentence_id===e.sentence_id&&t!==e),id=e.sentence_id;
  const draft=snapshots.at(id[0]==='D'?-2:-1)?.answer?.[+id.slice(1)-1];
  const r=e.result||draft||tries.find(t=>t.candidate)?.candidate;
  const selected=tries.filter(t=>t.stage==='check_sentence');
  const text=`<div class="row">${tag(id,'neutral')} ${verdict(e)} ${evtag(e)}<span class="sub">${selected.length} 次模型句检</span></div>`+
    (r?en(r.text):note('日志未保存该句原文。'))+(e.result?evidence(e.result.spans,'保留的引文'):'')+
    fold('核验过程 · '+tries.length+' 个事件',(draft?'<h4>关联草稿，进入核验前可能经过规则整理</h4>'+rowView(draft):'')+tries.map(eventBox).join('')+eventBox(e),w===17&&['R','B'].includes(a)&&((q===3&&id==='A6')||(q===11&&id==='A3')||(q===8&&id==='A3')||(q===7&&id==='A7')));
  return '<div class="card">'+text+'</div>'
 });
 const merged=ev.find(e=>e.stage==='compose');
 return note('D1… 是原稿句子，A1… 是重写候选。逐句结论与后续是否选入最终答案分开记录。')+
   (merged?fold('本轮组合结果 · '+merged.answer.length+' 句',evtag(merged)+rowsView(merged.answer)):'')+rows.join('');
}
