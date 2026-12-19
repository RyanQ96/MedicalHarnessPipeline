// Views over the archived events. Recheck and editing checks precede their
// decision records. Only accepted first-pass rechecks have a limits record.
function synthesis(ev) {
  const of = stage => ev.filter(e=>e.stage===stage)
  const section = (head,body) => '<div class="card"><h3>'+head+'</h3>'+body+'</div>'
  const ids = arr => (arr||[]).map(x=>tag(x)).join(' ') || tag('无')
  const marked = (e,head) => evtag(e)+' '+head+' '+(e.error?tag(e.error,'no'):'')
  const container = html => '<div class="section">'+html+'</div>'
  const yesno = (x,yes,no) => tag(x?yes:no,x?'yes':'no')
  const pool = last('scope_pool')||{}
  const cs = pool.candidates||{}, merge = last('scope_merge')||{}
  const labels = {identity:'研究身份',population:'研究对象',intervention:'干预',comparator:'对照',conditions:'条件'}
  const roles = obj => Object.entries(obj||{}).map(([key,v])=>note(esc(labels[key]||key)+'　'+ids(v))).join('')
  const selected = (id,r) => rowView(r,tag(id)+(merge.selected?.includes(id)?' '+tag('合并时选中','yes'):''))
  const picked = arr => (arr||[]).map(id=>selected(id,cs[id])).join('')
  const maprows = (obj,keep) => Object.entries(obj||{}).map(([id,r])=>rowView(r,
    tag(id)+' '+yesno(keep?.includes(id),'选中','未选'))).join('')
  const verdicts = all('reconsider_verdict').filter(v=>v.accept)
  const limits = all('recheck_limits')
  const before = [...(merge.answer||[]), ...verdicts.filter((v,i)=>limits[i]?.response?.compatible).map(v=>v.row)]
  const proposal = last('binding_write')?.response?.edits||[]
  const graph = last('binding_graph')
  const original = id => before[Number(String(id).slice(1))-1]

  // Report, Study and Scope can each include another round of paper reading.
  function reading(e) {
    switch(e.stage){
      case 'relevance_selection':
        return section(marked(e,'Relevance Selection'),paperList(e.before,'调整前')+
          paperList(e.keys,'调整后')+note('替换 '+Object.keys(e.promotions).length+' 篇')+
          Object.entries(e.promotions).map(([k,v])=>note(tag(v.replaces)+' → '+tag(k)+'　匹配 '+ids([...(v.identity||[]),...(v.subjects||[])])+'　得分 '+esc(v.score))).join(''))
      case 'study_expand':
        return section(marked(e,'Study Expansion'),paperList(e.added,'追加研究')+
          (e.added.length?Object.entries(e.reasons).map(([k,v])=>note(tag(k)+' '+esc(v.name)+' '+esc(v.code)+' · '+esc(v.anchor)+' · '+esc(v.score))).join(''):note('本轮未追加研究。')))
      case 'report_links':
        return fold('Report Links · #'+e.n+'　'+esc(e.sources[0])+'　保留 '+e.links.length+' 条',evtag(e)+readingMap(e))
      case 'report_read': {
        const checked=ev.filter(x=>x.stage==='report_check'&&x.key===e.key)
        return fold('Report Reader · '+esc(e.key)+'　'+checked.length+' 条送检，'+checked.filter(x=>x.accepted).length+' 条通过',
          marked(e,'')+article(e.key)+evidence(e.sources,'阅读窗口',false))
      }
      case 'study_map':
        return fold('Study Map · '+esc(e.key)+' '+esc(e.name)+'　'+e.findings.length+' 条发现',
          marked(e,'')+article(e.key)+roles(e.edges)+roles(e.registrations)+evidence(e.sources,'完整阅读窗口')+
          e.findings.map((f,i)=>container(tag('发现 '+(i+1))+en(f.text)+roles(f.bindings)+evidence(f.result,'结果行')+evidence(f.context,'条件行'))).join(''))
      case 'study_pick':
        return section(marked(e,'Study Pick'),note('送交核验的候选编号　'+ids(e.selected)))
      case 'study_repair': {
        const old = /^L\d+$/.test(e.candidate_id) ? get().events[Number(e.candidate_id.slice(1))] :
          all('study_check').find(x=>x.candidate_id===e.candidate_id&&!x.repair)
        return fold('Study Repair · '+esc(e.candidate_id)+'　'+tag(e.submitted?'提交修复句':'未提交新句'),
          marked(e,'')+(old?.candidate?rowView(old.candidate,evtag(old)+' 原候选')+verdict(old):''))
      }
      case 'report_check':
      case 'study_check':
        return fold('#'+e.n+' '+esc(e.candidate_id||e.key)+' '+(e.repair?'修复后 ':'')+
          yesno(e.accepted,'通过',e.usage?'模型未通过':'规则拦截')+' '+esc((e.candidate.text||'').slice(0,82))+(e.candidate.text.length>82?'…':''),
          marked(e,tag(e.key))+rowView(e.candidate)+note('结果行　'+ids(e.result_ids))+
          (e.context_ids?.length?note('条件行　'+ids(e.context_ids)):'')+verdict(e),false)
      case 'report_merge':
      case 'study_merge':
        return section(marked(e,e.stage==='report_merge'?'Report Merge':'Study Merge · '+esc(e.step)),
          note((e.fallback?'使用回退结果。':'')+'选中　'+ids(e.selected))+
          fold('候选与取舍 · '+Object.keys(e.options).length+' 条',maprows(e.options,e.selected))+
          fold('本次合并输出 · '+e.answer.length+' 句',rowsView(e.answer),e===ev.at(-1)))
      default: return ''
    }
  }
  if(cur==='report'||cur==='study') {
    const checks=ev.filter(e=>['report_check','study_check'].includes(e.stage))
    return note('展开每条候选可查看原句、原文和判定理由。'+checks.filter(e=>!e.accepted&&!e.usage).length+' 条未通过程序检查。候选通过后还要参与选句。')+ev.map(reading).join('')
  }
  if(cur==='scope') {
    const sel=last('scope_selection'), pick=last('scope_pick'), rev=last('scope_review')
    const extra=ev.map(reading).join('')
    const facets=pool.facets||[]
    const violations=ev.filter(e=>['scope_revision','scope_appeal'].includes(e.stage)).map(e=>{
      const rows=e.response?.violations||[]
      return section(marked(e,e.stage==='scope_revision'?'Scope Revision · 初次筛查':'Scope Appeal · 独立复核'),
        rows.length?rows.map(v=>container(tag(v.id,'no')+' '+esc(v.reason)+fold('查看这句和原文',picked([v.id])))).join(''):note('没有记录范围违规项。'))
    }).join('')
    return section(marked(sel,'Scope Selection'),paperList(sel.papers,'进入范围审核')+
      paperList(sel.added,'新增')+paperList(sel.removed,'移出')+(extra?fold('补读和复查记录',extra):''))+
      section(marked(rev,'Scope Review'),note('一条候选可以回答多个子问题。C 编号仅在本轮选句中使用。')+
      (facets.length?tbl(['子问题','对应候选'],facets.map(f=>[esc(f.part),ids(f.ids)])):note('未形成有效的子问题映射。'))+
      marked(pool,'Scope Pool')+note('入围　'+ids(pool.eligible))+
      fold('查看全部 '+Object.keys(cs).length+' 条候选与引用',Object.entries(cs).map(([id,r])=>selected(id,r)).join('')))+
      (pick?section(marked(pick,'Scope Pick'),note('模型提议　'+ids(pick.response?.ids))+
        fold('展开提议保留的句子',picked(pick.response?.ids))+note('程序会尝试为各子问题保留回答，再复核范围。')):'')+
      violations+section('送往合并',evtag(merge)+' '+(merge.fallback?tag('回退','no'):ids(merge.selected))+
        fold('查看合并时实际保留的单篇候选',picked(merge.selected)||note('没有选中的 C 编号。')))
  }
  if(cur==='contrast') {
    const e=last('contrast'), r=e.response||{}, veto=last('contrast_veto'), check=last('contrast_check')
    return section('两侧输入', [r.left,r.right].map(id=>selected(id,cs[id])).join('')+
      fold('其余可用候选',picked((merge.selected||[]).filter(id=>![r.left,r.right].includes(id)))))+
      section(marked(e,'Cross-Paper Synthesis'),tag(act(r.kind))+(r.text?en(r.text):note('没有生成比较句。'))+
      (veto?note(evtag(veto)+' '+tag(veto.reason,'no')+' 论文年份未能确认。'):'')+
      (check?evtag(check)+verdict(check):note('没有进入模型核验。'))+
      note(yesno(merge.relation,'进入合并结果','未加入合并结果')))
  }
  if(cur==='merge') return section(marked(merge,'Scope Merge'),
    (merge.fallback?note('触发回退。下方展示对已有答案筛选后实际留下的内容。'):note('选中的候选　'+ids(merge.selected)))+
    (merge.answer.length?merge.answer.map((r,i)=>rowView(r,tag('S'+(i+1))+' '+tag(merge.selected[i]||
      (match(r,merge.relation)?'跨文比较':'回退保留')))).join(''):note('合并后没有留下句子。下一步仍有机会补回候选。')))
  if(cur==='recheck') {
    const action=last('reconsider_action'), pick=last('reconsider_pick')
    let next=0, i=0
    const review=of('reconsider_verdict').map(v=>{
      const tests=ev.slice(next,ev.indexOf(v)).filter(t=>t.stage.startsWith('recheck_'))
      next=ev.indexOf(v)+1
      const limit=v.accept?limits[i++]:null
      const parts=tests.map(t=>{
        const r=t.response||{}
        if(t.stage==='recheck_link')return container(marked(t,'题目要求')+en(t.request)+source(t.span))
        return container(marked(t,({recheck_source:'原文支持',recheck_scope:'是否相关',recheck_novel:'新增信息'})[t.stage]||esc(t.stage))+
          (r.decision?tag(r.decision):'')+verdict(t))
      }).join('')
      return section(marked(v,esc(v.cid))+' '+yesno(limit?.response?.compatible,'追加','未追加'),rowView(v.row)+
        fold('初审过程',parts+note([['支持',v.support],['相关',v.scope],['新信息',v.novel],['已关联',v.linked],['日期',v.date_ok]]
        .map(([k,z])=>yesno(z,k+' ✓',k+' ×')).join(' ')))+verdict(v)+
        (limit?container(marked(limit,'范围终审')+verdict(limit)):note('未进入范围终审。')))
    }).join('')
    return section(marked(action,'Corrective Recheck'),verdict(action)+note('可用操作　'+ids(action.available))+
      (pick?note(marked(pick,'挑选候选　')+ids(pick.response?.ids)):'')+
      fold('进入复核前的答案 · '+merge.answer.length+' 句',rowsView(merge.answer)))+review+
      section('复核后的答案 · '+before.length+' 句',before.length?fold('查看全部句子',rowsView(before)):note('没有候选通过并留下，答案为空。'))
  }
  if(cur==='dependency') {
    const decisions=of('dependency_decision')
    if(!decisions.length)return note('这份答案没有引用多篇论文的句子，因此没有触发跨文核验。')
    let next=0
    return decisions.map(d=>{
      const parts=ev.slice(next,ev.indexOf(d)), split=parts.find(p=>p.stage==='dependency_split'), locals=parts.filter(p=>p.stage==='dependency_local')
      next=ev.indexOf(d)+1
      const row=before[d.index-1], joint=d.findings.joint||{}
      return section(marked(d,'Dependency Audit · S'+d.index),rowView(row)+verdict(d)+
        note('分开核对每篇论文，再判断合并后的推论。标签和解释均原样保留，可能彼此不一致。')+
        '<div class="columns">'+Object.entries(d.reports).map(([id,key],i)=>{
          const v=d.findings.local[id]||{}
          return container(tag(id)+' '+tag(key)+' '+evtag(split)+en(split?.response?.[id])+
            evidence(refs(row).filter(s=>data.spans[s]?.[0]===key),'这侧的原文')+
            evtag(locals[i])+' '+tag(v.status)+note(esc(v.reason)))
        }).join('')+'</div>'+container(evtag(parts.find(t=>t.stage==='dependency_joint'))+' 联合判断　'+
          ['R1','R2','comparison'].map(k=>tag(k+' · '+joint[k])).join(' ')+note(esc(joint.reason))))
    }).join('')
  }

  // Binding IDs use the position before edits. Multi-paper sentences are skipped.
  const gaps=last('binding_coverage')?.response?.gaps||[]
  const findings=uniq(graph.links.map(r=>r[0]).filter(id=>/^F\d+$/.test(id)))
  const graphInput=fold('查看原句及其引用 · '+findings.length+' 条',findings.map(id=>rowView(original(id),tag(id))).join(''))
  if(cur==='gaps')return section(marked(last('binding_coverage'),'Gap Planner'),
    note('下方的引文供复盘时核对。规划器当时只读到题目、句子和论文代号。')+graphInput+
    (gaps.length?gaps.map(g=>container(tag(g.finding)+' '+esc(g.missing))).join(''):note('没有提出缺口。'))+
    note('未被提到的句子　'+ids(findings.filter(id=>!gaps.some(g=>g.finding===id)))))
  function edit(item) {
    const row=original(item.finding), loc=item.placement==='prefix'?'放到句首':'插入 “'+esc(item.anchor)+'” 之后'
    const lines=(item.evidence||[]).map(l=>graph.spans[l]?source(graph.spans[l],l):tag(l+' 无对应原文','no')).join('')
    return rowView(row,tag(item.finding)+' 原句')+note(loc)+en(item.phrase)+
      fold('建议引用　'+ids(item.evidence),lines||note('未提供原文编号。'))
  }
  if(cur==='edit')return section(marked(last('binding_write'),'Writer'),graphInput+
    evidence(Object.values(graph.spans),'可用原文')+note('共提出 '+proposal.length+' 条补写建议。'))+
    proposal.map((item,i)=>section('建议 '+(i+1),edit(item))).join('')
  if(cur==='gate')return of('binding_decision').map(d=>{
    const item=proposal.find(p=>p.finding===d.finding)
    const prev=get().events[d.n-2], check=prev?.stage==='binding_check'?prev:null
    const year=d.flags.includes('invalid_text')&&/\b(?:19|20)\d{2}\b/.test(item.phrase)
    return section(marked(d,esc(d.finding))+' '+yesno(d.accepted,'采纳','不采纳'),edit(item)+
      note(flags(d.flags))+(year?note('补写短语含四位年份，触发插入限制。'):'')+
      (check?evtag(check)+verdict(check):note('程序检查已拦截，未调用模型核验。'))+
      (d.accepted?rowView(get().final[Number(d.finding.slice(1))-1],tag('修改后','yes')):note('保留原句与原引文。')))
  }).join('')
}
