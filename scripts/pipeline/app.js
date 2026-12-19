const $=s=>document.querySelector(s);
const esc=v=>String(v??'').replace(/[&<>"']/g,k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[k]));
const pad=n=>String(n).padStart(2,'0'), sum=xs=>xs.reduce((a,b)=>a+b,0), uniq=xs=>[...new Set(xs)];
const tag=(v,c='')=>`<span class="tag ${c}">${esc(v)}</span>`;
const fold=(title,body,open=false,attrs='')=>`<details ${open?'open':''} ${attrs}><summary>${title}</summary>${body}</details>`;
const pre=v=>`<pre>${esc(typeof v==='string'?v:JSON.stringify(v,null,2))}</pre>`;
const en=t=>`<div class="quote" lang="en">${esc(t)}</div>`;
const note=t=>`<p class="note">${t}</p>`;
const tip=(t,p,bad=false)=>`<div class="advice ${bad?'bad':''}"><h3>${t}</h3><p>${p}</p></div>`;
const tbl=(head,rows)=>`<div class="ledger"><table><thead><tr>${head.map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>'<tr>'+r.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`;
const payload=JSON.parse($('#payload').textContent);
async function unzip(key,parse=true){
 const raw=Uint8Array.from(atob(payload[key]),c=>c.charCodeAt(0));
 const stream=new Blob([raw]).stream().pipeThrough(new DecompressionStream('gzip'));
 const s=await new Response(stream).text();
 return parse?JSON.parse(s):s;
}
const names={
16:['糖尿病治疗与心血管风险','房颤初始节律控制','心衰与射血分数','基础胰岛素与低血糖','儿童尿路感染预防','两项试验的四组治愈率','婴幼儿 RSV 预防','偏头痛预防','端粒酶与细胞寿命','骨钙素缺失与小鼠表型','斑马鱼视网膜再生','巨噬细胞与适应性产热'],
17:['癌症相关血栓与出血','骨髓瘤与早期移植','尿路上皮癌与 5% 阈值','卵巢癌维持治疗','肾去神经术与血压','感染性休克与生存','地塞米松与生存','基底动脉闭塞与时间窗','SIRT6、寿命与代谢','ATP 与分子马达','细胞重编程与肿瘤','PTBP1 与神经元转化']};
const variants={16:{A:'Baseline',R:'Raw',B:'Table',C:'Graph',D:'Graph + Plan'},17:{A:'Baseline',C:'Late Graph',D:'Graph + Plan',R:'Early Graph',B:'Early + Audit'}};
const descriptions={
 '16A':'基线在选句后复核一次，不加末轮图编辑。','16R':'用原文和现有句子补充研究条件。','16B':'把同一批关系按字段做成表格，再交给 Writer。','16C':'直接将论文、结果与原文行之间的关系交给 Writer。','16D':'先列缺口，再让 Writer 对照关系图和原文补写。',
 '17A':'复用 W16 基线。','17C':'回答生成后，再按研究关系图补条件。','17D':'回答生成后，先列缺口，再按研究关系图补条件。','17R':'初稿和逐篇阅读之前，先将题目要求与原文行关联。','17B':'从 R 的答案出发，附加跨论文逐句核验。'};
const phases=['Retrieve','Compose','Verify','Synthesize','Evaluate'];
const modules={
 plan:[0,'Question Planner','把题目拆成待回答的子问题，生成检索词和可能的年份下限。这里还没有参考答案。'],
 search:[0,'Initial Retrieval','按不同检索词搜集论文、重排，再挑出首批原文片段。检到一篇论文不保证它的关键句进入写作窗口。'],
 early:[1,'Question Graph','在下笔前尝试把问题中的短语指向具体结果，再连到同一篇论文里的研究对象、处理、定义和时间。空图也会带着额外写作指令进入下一步。'],
 latermap:[1,'Updated Question Graph','扩检后的证据集合发生改变。重新为题目条件选择结果行，供再次写作使用。'],
 refresh:[2,'Evidence Refresh','在重写之后为逐句检查补充原文记录。这些行不一定进入过 Writer 的输入。'],
 draft:[1,'Draft Writer','模型用同一份输入独立写三次，每次都看相同的首批证据，读不到前一稿。系统沿用最后一份非空稿，随后检查统计区间。这里没有优选三稿的步骤。'],
 expand:[1,'Query Expansion','固定执行一轮扩检。模型只看原题和原检索词来补充查询。检索完成后，系统先保留草稿引文，再填充新片段。D 组另有一个会读取现有答案的 Gap Planner。'],
 focus:[1,'Paper Selection','围绕问题类型缩小候选论文范围，保留供复核的已有片段。这里能看到论文进入写作窗口前的选择。'],
 memory:[1,'Evidence Memory','把研究结果与必要的上下文放在一起，记录交给 Writer 的证据。此时的窗口和后面逐篇重读的范围可能不同。'],
 write:[1,'Focused Writer','用新证据写出候选答案。核验时 D 表示原有草稿，A 表示新答案。这里的 D、A 是句子编号前缀，与实验组无关。'],
 claim:[2,'Claim Verifier','逐句查找直接证据，必要时重读同一来源，核验原句或缩窄说法。点开句子可看每个尝试、规则标记和取舍。'],
 report:[2,'Report Reader','在单篇论文内阅读标题和摘要，按研究结果提出候选。先过数值与归属规则，通过后才有机会送给模型核验。'],
 study:[2,'Study Binding','把研究、人群、干预、对照和结果连回原文。对部分未通过的候选尝试同文修复，再按编号合并。'],
 scope:[3,'Scope Selection','从历史可用候选中重新挑选。先映射到问题各部分，再复核研究、时间和人群限制。此前落选的句子仍可能在这里回来。'],
 contrast:[3,'Cross-Paper Synthesis','用两篇报告的候选写一条关系句。检查两侧各自的引文以及一致、分歧或可比性限制。仅凭显著性不同不能断定疗效不同。'],
 merge:[3,'Scope Merge','把选中的结果和通过核验的跨文对比句组合起来。若完全被拦截，查看回退结果。'],
 recheck:[3,'Corrective Recheck','在已有候选池里最多进行一次补救。前面的支持、相关性和新信息检查通过后，还要再次核对范围。'],
 graph:[3,'Evidence Graph','把每条单篇结论 F 对应到它所属的论文 P 和原文行 L。选择一个 F，逐项看 Planner、Writer 及规则的真实处理。'],
 gaps:[3,'Gap Planner','只看题目、现有的单篇句子和论文代号，最多提出四个缺口。它没有看到原文行、文章标题和发表年份元数据。'],
 edit:[3,'Graph Writer','把已有句子、原文行和关系交给 Writer。只允许补写短语。模型提出的修改还要经过检查，不能直接进入答案。'],
 gate:[3,'Edit Verifier','先检查插入位置、年份、引文归属及数值，再根据原文做盲核验。程序提前拦截时没有模型裁决。'],
 dependency:[3,'Dependency Audit','把跨论文句拆开，分别核对每一侧，再检查共同推论。只有经确认的错误才可删句，未判定的句子仍保留。'],
 final:[4,'Sentence Support','这是最终提交的每一句。展开可看实际挂在该句的原文、生成期相同句子的检查记录和独立 Qwen 评审理由。后者只核对本句自己的引文。'],
 coverage:[4,'Coverage Judge','参考事实在写作完成后才参与离线评估。两位匿名 AI 读者分别找出足以回答该事实的句子组合，双方都认可才记 1。']
};
const [pos,title,desc]=[k=>modules[k][0],k=>modules[k][1],k=>modules[k][2]];
const cache={},oldReports={};
let prompts,w=16,q=6,a='D',cur='graph',tab='run',mode='flow',finding=2,other='C',data,path,seq=0;
const get=(id=a)=>data.arms[id], all=(key,id=a)=>get(id).events.filter(e=>e.stage===key);
const last=(key,id=a)=>all(key,id).at(-1), refs=(e)=>e?.spans||[];
const count=v=>v.groups.filter(g=>g.every(p=>p.length)).length;
const support=v=>v.final.filter(r=>r.support==='full').length;
const go=(t,code,arm=a,id=q,ver=w)=>`<button class="link" data-open="${ver}/${id}/${arm}/${code}">${esc(t)}</button>`;
const evbtn=(n,label='')=>`<button class="evlink" data-ev="${n}">#${n} ${esc(label)}</button>`;
const showStatus=(n)=>tag(n===2?'两票 · 计分':n===1?'一票 · 分歧':'零票',n===2?'yes':n?'no':'');
const who=e=>e.usage?.model?.split('/').at(-1)||'规则或汇总';
const cleanEvent=e=>Object.fromEntries(Object.entries(e).filter(([k])=>k!=='n'&&k!=='node'));
function group(events,arm){
 let state='plan',nodes=[];
 const push=k=>{if(nodes.at(-1)?.code!==k)nodes.push({code:k,ev:[]})};
 const steps={plan:'plan',question_links:'early',expand:'expand',action:'expand',route:'focus',focus_papers:'focus',focus_core:'focus',
 result_memory:'memory',writer_input:'memory',focus_write:'write',locate_result:'claim',readback:'claim',check_revision:'claim',check_sentence:'claim',claim_decision:'claim',
 relevance_selection:'report',report_links:'report',report_read:'report',report_check:'report',report_merge:'report',
 study_expand:'study',study_map:'study',study_pick:'study',study_check:'study',study_repair:'study',study_merge:'study',
 scope_selection:'scope',scope_review:'scope',scope_pool:'scope',scope_pick:'scope',scope_revision:'scope',scope_appeal:'scope',contrast:'contrast',contrast_veto:'contrast',contrast_check:'contrast',scope_merge:'merge',binding_graph:'graph',binding_coverage:'gaps',binding_write:'edit',binding_check:'gate',binding_decision:'gate'};
 for(const [i,e] of events.entries()){
   const k=e.stage;let m=steps[k];
   if(k==='question_links'&&nodes.some(x=>x.code==='expand'))m='latermap';
   if(k==='result_memory'&&['write','refresh'].includes(state))m='refresh';
   if(k==='retrieve')m=e.tag==='initial'?'search':e.tag==='SEARCH_EXPANDED'?'expand':'focus';
   if(k==='compose')m=e.changes!==undefined?'claim':(['search','early','draft'].includes(state)&&!nodes.some(x=>x.code==='expand')?'draft':'write');
   if(k==='select'||k==='intervals'||k==='w14_step')m=state;
   if(k.startsWith('recheck_')||k.startsWith('reconsider_'))m='recheck';
   if(k.startsWith('dependency_'))m='dependency';
   if(!m)throw Error('未识别的阶段 '+k);
   if(m==='report'&&['scope','study'].includes(state))m=state;
   if(m==='study'&&state==='scope')m='scope';
   state=m;push(m);e.n=i+1;e.node=nodes.length-1;nodes.at(-1).ev.push(e);
 }
 if(data.qid.startsWith('W17_')&&arm==='B'&&!nodes.some(v=>v.code==='dependency'))push('dependency');
 push('final');push('coverage');
 return nodes;
}
function label(k){return k==='graph'&&w===16&&a==='B'?'Study Table':k==='graph'&&a==='R'?'Raw Evidence':k==='edit'&&w===16&&['B','R'].includes(a)?'Evidence Writer':title(k)}
function nodeText(node,id=a){
 const k=node.code,ev=node.ev,v=get(id),of=k=>ev.filter(e=>e.stage===k),one=k=>of(k).at(-1),len=x=>(x||[]).length;
 const checked=ev.filter(e=>['study_check','report_check','binding_decision'].includes(e.stage));
 const checkedText=`${checked.filter(e=>e.accepted).length}/${checked.length} 候选通过`;
 switch(k){
 case 'plan':return `${len(ev[0].plan.queries)} 个查询 · ${len(ev[0].plan.facets)} 个子目标`;
 case 'search':return `${one('retrieve')?.total_docs} 篇 → ${len(one('select')?.spans)} 个片段`;
 case 'latermap':case 'early':return `保留 ${len(ev[0].links)} 条 · 丢弃 ${ev[0].rejected} 条关联`;
 case 'draft':return of('compose').length+' 次生成 · '+of('compose').map(e=>len(e.answer)).join(' → ')+' 句';
 case 'expand':return `新增 ${one('retrieve')?.new_docs||0} 篇 · ${v.stats.expanded_size} 个片段`;
 case 'focus':if(!one('focus_papers'))return '沿用扩检窗口 · '+(one('route')?.kind||'');return `${len(one('focus_papers')?.pool)} 篇候选 · 选中 ${len(one('focus_papers')?.keys)} 篇`;
 case 'refresh':return of('result_memory').length+' 份补充记录';
 case 'memory':if(!one('writer_input'))return of('result_memory').length+' 份结果记录';return `${of('result_memory').length} 份记录 · ${len(one('writer_input')?.spans)} 行输入`;
 case 'write':return `${len((one('focus_write')||one('compose'))?.answer)} 句候选`;
 case 'claim':return `${of('claim_decision').length} 次取舍 · 舍弃 ${of('claim_decision').filter(e=>!e.result).length} 句`;
 case 'report':return `${of('report_read').length} 篇 · ${checkedText}`;
 case 'study':return `${of('study_map').length} 篇 · ${checkedText}`;
 case 'scope':return `${Object.keys(one('scope_pool')?.candidates||{}).length} 条候选 · ${len(one('scope_pool')?.eligible)} 条入围`;
 case 'contrast':return one('contrast_check')?.response?.supported?'对比句通过':one('contrast_check')?'对比句被拒':'未采纳对比句';
 case 'merge':return `保留 ${len(ev.at(-1).answer)} 句`;
 case 'recheck':return one('reconsider_action')?.action==='STOP'?'STOP · 未追加':`初审通过 ${of('reconsider_verdict').filter(e=>e.accept).length} · 终审通过 ${of('recheck_limits').filter(e=>e.response?.compatible).length}`;
 case 'graph':return `${Object.keys(ev[0].spans).length} 行 · ${ev[0].links.length} 条内部关联`;
 case 'gaps':return `${len(ev[0].response?.gaps)} 条缺口提示`;
 case 'edit':return `${len(ev[0].response?.edits)} 条补写建议`;
 case 'gate':return checkedText;
 case 'dependency':return `${of('dependency_decision').length} 句 · 移除 ${of('dependency_decision').filter(e=>e.removed).length} 句`;
 case 'final':return v.final.length?`${support(v)}/${v.final.length} 句完整支持`:'空答案 · 无句可评';
 case 'coverage':return `${count(v)}/4 条 · ${v.groups.filter(g=>g.filter(p=>p.length).length===1).length} 条分歧`;
 }
}
function initialize(d){
 data=d;
 for(const [arm,s] of Object.entries(d.arms)){
  if(s.base)s.events=get(s.base).events.map(e=>({...e})).concat(s.events);
  s.path=group(s.events,arm);
 }
 return d;
}
function renderHead(){
 const v=get();
 $('#controls').innerHTML=`<div><label>实验轮次</label><div class="tog">${[16,17].map(z=>`<button class="${w===z?'on':''}" data-w="${z}">W${z}</button>`).join('')}</div></div>
 <div><label for="question">选择题目 · 轮次之间题号独立</label><select id="question">${names[w].map((t,i)=>`<option value="${i+1}" ${i+1===q?'selected':''}>Q${pad(i+1)}　${t}</option>`).join('')}</select></div>
 <div class="armctl"><label>选择路径 · 同轮可逐步对照</label><div class="tog">${Object.entries(variants[w]).map(([k,t])=>`<button title="${esc(descriptions[w+k])}" data-arm="${k}" class="${a===k?'on':''}">${k} · ${t}</button>`).join('')}</div></div>`;
 $('#hero').innerHTML=`<div><div class="q">${esc(captions[w][q-1])}</div><div class="note">${esc(descriptions[w+a])}</div>${fold('展开原始英文题目',en(data.question))}</div>
 <div class="metrics"><div><small>事实覆盖</small><strong>${count(v)} / 4</strong></div><div><small>引文完整支持</small><strong>${v.final.length?support(v)+' / '+v.final.length:'—'}</strong></div><div><small>执行事件</small><strong>${v.events.length}</strong></div></div>`;
 document.querySelectorAll('.shortcuts button').forEach(b=>b.classList.toggle('on',b.dataset.open.startsWith(w+'/'+q+'/')));
}
function rail(){
 essentials();
 const idx=path.findIndex(n=>n.code===cur);
 const old=$('#rail').scrollTop;
 $('#rail').innerHTML='<div class="railhead">实际执行路径　·　点选模块</div>'+path.map((n,i)=>{
  const hot=['gate','claim','scope','merge','dependency','final','contrast'].includes(n.code)&&(
    n.ev.some(e=>e.accepted===false||e.response?.supported===false||e.reason==='inconclusive'||e.action==='omit'||e.fallback===true)
     ||(n.code==='final'&&(!get().final.length||support(get())!==get().final.length)));
  return (i===0||pos(n.code)!==pos(path[i-1].code)?`<div class="group">${phases[pos(n.code)]}</div>`:'')+
  `<button data-step="${i}" class="node ${idx===i?'on':hot?'hot':''}" aria-current="${idx===i?'step':'false'}"><span class="dot">${pad(i+1)}</span><span>${label(n.code)}<small>${esc(nodeText(n))}</small></span></button>`
 }).join('');
 const s=$('#rail'), active=s.querySelector('.node.on');s.scrollTop=old;
 if(innerWidth>850){
   if(active.offsetTop<s.scrollTop+44||active.offsetTop+active.offsetHeight>s.scrollTop+Math.min(390,s.clientHeight))s.scrollTop=Math.max(0,active.offsetTop-Math.min(100,s.clientHeight*.25));
 }else s.scrollLeft=Math.max(0,active.offsetLeft-20);
 const phaseNotes=['初选 '+get().events[2].spans.length+' 个片段','从初稿到重写','逐句与逐篇复核','选句、合并与补救',nodeText(path.at(-1))];
 $('#phase').innerHTML=phases.map((t,i)=>`<button data-step="${path.findIndex(e=>pos(e.code)===i)}" class="${pos(cur)===i?'on':''}"><b>${t}</b><small>${esc(phaseNotes[i])}</small></button>`).join('');
}
function buttonStep(i,t){return `<button data-step="${i}" ${path[i]?'':'disabled'}>${esc(t)}</button>`}
function draw(move=false){
 renderHead();rail();drawPanel();
 if(move&&(!$('#diagram').hidden||$('#pane').getBoundingClientRect().top<0||innerWidth<850))$('#pane').scrollIntoView({block:'start'});
}
function drawPanel(){
 const i=path.findIndex(n=>n.code===cur),n=path[i],ev=n.ev;
 const detailTitle=['graph','edit'].includes(cur)&&w===16&&['R','B'].includes(a)?'此组把同一批原文提供给 Writer。R 只展示原文，B 另给结构化字段。图中画出的对应关系供复盘使用。':desc(cur);
 $('#step').innerHTML=`<div class="kicker">W${w} · Q${pad(q)} · ARM ${a} &nbsp;/&nbsp; STEP ${pad(i+1)} OF ${path.length} &nbsp; ${ev.length?'#'+ev[0].n+(ev.length>1?'–'+ev.at(-1).n:''):'离线或未触发'}</div>
 <div class="mhead"><h2>${label(cur)}</h2><div class="op">${buttonStep(i-1,'← 上一步')}${buttonStep(i+1,'下一步 →')}</div></div>
 <p class="intro">${detailTitle}</p><div class="tabs">${[['flow','本步结果'],['events','执行记录 '+ev.length],['prompts','Prompt'],['compare','两组对照']].map(([k,t])=>`<button data-mode="${k}" class="${mode===k?'on':''}">${t}</button>`).join('')}<button data-module="final" class="last">逐句核验</button><button data-module="coverage">看评分</button></div>`;
 const html=mode==='flow'?renderStage(n):mode==='events'?renderEvents(ev):mode==='prompts'?promptPane(n):comparePane();
 $('#detail').innerHTML=html+`<div class="footnav">${buttonStep(i-1,path[i-1]?'← '+label(path[i-1].code):'起点')}${i===path.length-1?go('回到起点',path[0].code):buttonStep(i+1,label(path[i+1].code)+' →')}</div>`;
}
async function start(ver,num,arm,code,move=false){
 const id=++seq,key=ver+'-'+num;
 if(!cache[key]){
   $('#notice').hidden=false;
   const d=await unzip(key);if(id!==seq)return;
   cache[key]=initialize(d);
 }
 w=ver;q=num;a=arm;data=cache[key];path=get().path;mode='flow';
 other=a==='A'?(w===16?'C':'R'):'A';if(w===16&&a==='D')other='C';if(w===17&&a==='B')other='R';
 cur=path.some(n=>n.code===code)?code:'final';finding=w===16&&q===6?2:1;
 $('#notice').hidden=true;view('run');draw(move);
}
function view(id){
 tab=id;
 document.querySelectorAll('nav [data-tab]').forEach(b=>b.classList.toggle('on',b.dataset.tab===id));
 $('#work').hidden=id!=='run';$('#story').hidden=id!=='story';$('#prior').hidden=!id.startsWith('old');
 if(id==='story'&&!$('#story').hasChildNodes())$('#story').innerHTML=scoreStory();
}
async function switchTab(id){
 view(id);window.scrollTo(0,0);
 if(!id.startsWith('old'))return;
 const ver=+id.slice(3),num=w===ver?q:ver===16?6:8;
 if(!oldReports[id])oldReports[id]=await unzip(id,false);
 if(tab!==id)return;
 $('#prior').innerHTML=`<div class="orig mhead"><strong>W${ver} · 原始交互报告</strong>${go('进入这道题的执行回放',ver===16?'graph':'coverage',ver===16?'D':'R',num,ver)}</div><iframe sandbox="allow-scripts" title="W${ver} original report"></iframe>`;
 const js=`document.getElementById("pick").value="W${ver}_EXT_${pad(num)}";document.getElementById("pick").dispatchEvent(new Event("change"));`;
 $('#prior iframe').srcdoc=oldReports[id].replace('</body>','<script>'+js+'<\/script></body>');
}
function focusEvent(n){
 const e=get().events[n-1];if(!e)return;
 cur=path[e.node].code;mode='events';rail();drawPanel();
 const el=$('#ev'+n);if(el){el.open=true;el.scrollIntoView({block:'center'});}
}
function change(i){if(!path[i])return;cur=path[i].code;mode='flow';rail();drawPanel();if($('#pane').getBoundingClientRect().top<0)$('#pane').scrollIntoView({block:'start'});}
document.addEventListener('change',e=>{
 if(e.target.id==='question')start(w,+e.target.value,a,cur);
 if(e.target.id==='other'){other=e.target.value;drawPanel();}
});
document.addEventListener('input',e=>{if(e.target.id==='findEvent'){
 const t=e.target.value.toLowerCase().trim();
 document.querySelectorAll('.rawEvent').forEach(d=>{d.hidden=!d.textContent.toLowerCase().includes(t)});
}});
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;const d=b.dataset;
 if(d.tab)return switchTab(d.tab);
 if(d.open){const [v,i,x,k]=d.open.split('/');return start(+v,+i,x,k,true)}
 if(d.w)return +d.w===16?start(16,6,'D','graph'):start(17,8,'R','coverage');
 if(d.arm){
   let target=cur;
   if(['R','B'].includes(d.arm)&&w===17&&['graph','gate','edit','gaps'].includes(cur))target='early';
   if(['C','D'].includes(d.arm)&&['early','latermap','dependency'].includes(cur))target='graph';
   if(cur==='gaps'&&d.arm==='C')target='graph';
   return start(w,q,d.arm,target)
 }
 if(d.step!==undefined||d.module){
   change(d.module?path.findIndex(n=>n.code===d.module):+d.step);
   if(!$('#diagram').hidden)$('#pane').scrollIntoView({block:'start'});
   return;
 }
 if(d.mode){mode=d.mode;return drawPanel()}
 if(d.ev)return focusEvent(+d.ev);
 if(d.fid){finding=+d.fid;drawPanel();$('#selectedFinding')?.scrollIntoView({block:'nearest'});}
 if(d.line){const line=$('#line'+d.line);if(line){line.open=true;line.scrollIntoView({block:'center'});}}
});
function fail(e){console.error(e);$('#notice').hidden=false;$('#notice').textContent='加载失败。请下载 HTML 后在新版 Chrome、Edge 或 Safari 中打开。 '+e.message}
window.addEventListener('unhandledrejection',e=>fail(e.reason));
async function boot(){prompts=await unzip('prompts');await start(16,6,'D','graph')}
