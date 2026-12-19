function mapDiagram(){
 const region=$('#diagram');
 const phaseTitle=['题目与初检','写作与扩检','逐句逐篇核验','合并与修改','离线评价'];
 const lanes=phases.map((t,j)=>{
  const nodes=path.map((m,i)=>{
   if(pos(m.code)!==j)return '';
   const e=m.ev,v=m.code;
   const signal=(v==='early'||v==='latermap'||v==='graph'||v==='gaps'||v==='dependency')?'addition':'';
   const ref=e.length?'#'+e[0].n+(e.length>1?'–'+e.at(-1).n:''):v==='dependency'?'未触发':'离线评估';
   return `<button class="mapNode ${v===cur?'chosen':''} ${signal}" data-map="${i}"><small>${pad(i+1)}　${ref}</small>
     <b>${esc(label(v))}</b><span>${esc(nodeText(m))}</span></button>`;
  }).join('');
  return `<div class="lane"><div class="phaseTitle"><b>${j+1} · ${t}</b><small>${phaseTitle[j]}</small></div>${nodes}</div>`;
 }).join('');
 const route=w===16?'五组共用 A 的初始答案。R 给原句和原文，B 再给关系表，C 用连线表达这些关系，D 额外给缺口清单。':'五组在第一次写作前共用初检。A、C、D 使用同一份已写好的基线答案。R 从第一稿起改变输入。B 只在 R 之后追加跨论文检查。';
 region.innerHTML=`<div class="mhead"><h3>W${w} · Q${pad(q)} · ${a}　执行全图</h3><button data-foldmap="close">收起全图 ↑</button></div>
 <p class="note">${route} 竖向沿箭头走，按编号跨列。绿色边框标出实验模块，深色是当前步骤。未触发的跨文检查单独标记。</p>
 <div class="lanes">${lanes}</div>
 <div class="note">可在上方切换组别，查看模块出现与消失。最后一列使用评估数据，不会传回生成阶段。轨迹事件编号包含并行调用返回后的日志顺序。</div>`;
}
function essentials(){
 const elem=$('#mapbar');
 elem.innerHTML=`<button class="solid" data-foldmap="toggle" aria-expanded="${!$('#diagram').hidden}">${$('#diagram').hidden?'展开完整流程图 ↓':'收起完整流程图 ↑'}</button>
 <span class="sub">W${w} · Q${pad(q)} · ${a}　${path.length} 步</span><span class="fill"></span>
 <button data-module="claim">候选句的去留</button><button data-module="final">最终逐句核验</button><button data-module="coverage">两位评审投票</button>`;
 mapDiagram();
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;
 if(b.dataset.foldmap){const d=$('#diagram');d.hidden=b.dataset.foldmap==='close'||!d.hidden;essentials();
 if(!d.hidden)$('#mapbar').scrollIntoView({block:'start'});}
 if(b.dataset.map!==undefined){change(+b.dataset.map);$('#pane').scrollIntoView({block:'start'});}
});
