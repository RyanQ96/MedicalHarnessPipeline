// W17 frozen pilot. Sentence numbers below are final positions, decoded from
// the masked packet IDs with scripts.w8_blind.build (seed 781342, ACDRB).
function scoreStory() {
  const go = (path, label) => `<button type="button" data-open="${path}">${label} ↗</button>`
  const heading = (k, title) => `<div class="s17label">${k}</div><h2>${title}</h2>`
  const flow = (nodes, joins = []) => `<div class="s17flow">${nodes.map(([key,text],i) =>
    `${i ? '<span aria-hidden="true">'+(joins[i-1] || '→')+'</span>' : ''}<div><b>${key}</b>${text}</div>`).join('')}</div>`
  // One cell per reader. Empty strings mean no accepted group for this arm.
  const changes = [
    ['8.2','把 12 小时和 46% 对上号', ['', ''], ['S3 + S4','S3 + S4'],
      'A 的 S2 已写出 46% 对 23%，但两位评审都认为引文没把 12 小时内随机分组和内科对照交代清楚。A 的比较句也提到 12 小时，但没有直接引用分组依据。R 的 S3 引用了试验方法，评审结合 S4 的比较和两句引文给分。',
      'R 的 #62 locate_result 回看原文，#64 check_sentence 通过改写。#167 contrast 写出跨试验比较，#169 scope_merge 保留两句。','claim'],
    ['4.1','SOLO1 的入组条件和疗效', ['', 'S1'], ['S1 + S2 + S3','S1 + S3'],
      'A 已有 BRCA 突变患者和风险比 0.30。评审一还要求说明入组限制和铂类化疗后缓解的背景。R 用三句话分别交代限制、背景、疗效，评审二只用首尾两句。',
      'R 的 S1 见 #33 focus_write，S2、S3 见 #139 study_map。三句在 #177 scope_merge 汇合。','study'],
    ['9.3','哪项研究测到了更低的 IGF1？', ['S1 + S3',''], ['S4','S4'],
      'A 的 S3 写了雄性转基因小鼠血清 IGF1 更低。评审二认为它紧跟另一项研究，归属含糊。R 的 S4 把这个比较明确归给 2012 年的研究。',
      'R 的 #112 contrast 把两项研究写进同一句。#114 scope_merge 保留了这句。','contrast'],
    ['9.4','哪项研究解释了肝脏怎样维持产糖？', ['S4',''], ['S3','S3 + S4'],
      'A 已写出老年转基因小鼠更好地利用乳酸和甘油。R 的 S3 给出机制与出处，S4 明说研究年份是 2021 年。评审二把两句合起来才认可。',
      'R 的 S3 来自 #86 study_map，S4 见 #112 contrast。这里两位评审采用的句组不同。','contrast'],
    ['12.1','把实验操作、动物和转化结果放在一起', ['', ''], ['S1','S1'],
      'A 分散提到 PTBP1、动物模型和细胞转化。R 的 S1 把降低 PTBP1、化学诱导的帕金森病小鼠模型和中脑星形胶质细胞转成多巴胺能神经元连起来。这是对该研究报告内容的复述。',
      'R 在 #114 report_links 关联题意与文献，#116 report_check 通过 S1，#192 scope_merge 保留。另两句 S4、S5 只获部分支持。','report'],
    ['3.2','IC2/3 缺了具体的 5% 门槛', ['S1 + S2','S1 + S2'], ['', ''],
      'A 用 S1 定义肿瘤浸润免疫细胞的 PD-L1 表达比例至少为 5%，S2 给出这组患者的疗效。R 的 S3 保留了 IC2/3 和风险比 0.87，却没写阈值。两位评审都不给分。',
      'R 的最终 4 句全部获充分支持。已写的句子都有出处，仍然可能漏答题目要求。','final'],
    ['9.1','还提到雄性，但缺了显著性比较', ['S1','S1 + S5'], ['', ''],
      'A 明说 2012 年研究中只有雄性转基因小鼠相对野生型的寿命显著延长。R 的 S4 概括了雌雄差异，却没保留这项明确比较。',
      '同一句 S4 帮 9.3 和 9.4 补全年份，也省掉了 9.1 要求的细节。Q9 合计多 1 分。','contrast']
  ]
  const ballots = (a, v) => `<div><b>${a}</b>${v.map((g,i) =>
    `<span class="${g?'s17yes':'s17no'}">评审${i?'二':'一'} ${g?'✓ '+g:'未认可'}</span>`).join('')}</div>`
  function flip([id,title,a,r,why,stage,route]) {
    const q = id.split('.')[0], up = r.every(Boolean)
    return `<details><summary><strong class="${up?'s17yes':'s17no'}">${up?'+1':'−1'}</strong>
      <b>${id}</b> · ${title} <small>${a.filter(Boolean).length} 票 → ${r.filter(Boolean).length} 票</small></summary>
      <div class="s17body"><div class="s17pair">${ballots('A',a)}${ballots('R',r)}</div>
      <p>${why}</p><p class="s17note">${stage}</p>
      ${go('17/'+q+'/R/coverage','Q'+q+' · 看两份评语')} ${go('17/'+q+'/R/'+route,'回放这一步')}</div></details>`
  }
  const metric = (label, question, a, na, r, nr, text) =>
    `<div class="s17metric"><div class="s17label">${label}</div><h3>${question}</h3>
      ${[['A',a,na],['R',r,nr]].map(([name,v,n]) =>
        `<div class="s17bar"><b>${name}</b><span><i style="width:${100*v/n}%"></i></span><b>${v}/${n}</b> ${(100*v/n).toFixed(1)}%</div>`).join('')}
      <p>${text}</p></div>`
  const cases = [
    ['没有得分点变化','Q1、2、5、6、7、10、11','30/31','27/31','1 → 4','Q2 两版各 1 句。R 还多了 Q7 S3、Q10 S5、Q11 S2 三句。Q5 从 2 句变成空白。'],
    ['只丢分','Q3','10/10','4/4','0 → 0','少了 6 句，留下的每句都获充分支持。'],
    ['至少新增一个得分点','Q4、8、9、12','19/21','18/20','2 → 2','A 在 Q8、Q12 各有 1 句。R 的 2 句都在 Q12，均未用于新增得分。']
  ]
  return `<article class="story17" lang="zh-CN">
  <style>
    .story17{max-width:1090px;margin:28px auto 48px;line-height:1.75;font-variant-numeric:tabular-nums}
    .story17 section{padding:clamp(16px,3vw,30px);background:var(--paper);border:1px solid var(--line);border-radius:15px;margin-top:16px}
    .story17 h1,.story17 h2,.story17 h3{margin:4px 0 12px}
    .story17 .s17label{font-size:12px;color:var(--teal);font-weight:750;letter-spacing:1.4px}
    .story17 .s17note,.story17 small{color:var(--mute);font-size:14px;font-weight:400}
    .story17 .s17pair,.story17 .s17cases{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin:15px 0}
    .story17 .s17cases{grid-template-columns:repeat(3,minmax(0,1fr))}
    .story17 .s17pair>div,.story17 .s17cases>div,.story17 .s17flow>div{border-radius:12px;background:#f3f7f7;padding:14px}
    .story17 .s17pair>div:last-child,.story17 .s17flow>div:last-child{background:#e8f5f1}
    .story17 .s17bar{display:grid;grid-template-columns:16px 1fr 56px 58px;align-items:center;gap:7px;margin:5px 0}
    .story17 .s17bar span{height:10px;border-radius:5px;background:#d5e2e4}
    .story17 .s17bar i{height:100%;display:block;background:#5b7587;border-radius:inherit}
    .story17 .s17bar+.s17bar i{background:var(--teal)}
    .story17 .s17metric p,.story17 .s17cases p{margin-top:10px;font-size:14px}
    .story17 .s17flow{display:flex;gap:10px;align-items:stretch;margin:15px 0}
    .story17 .s17flow>div{flex:1;min-width:0}
    .story17 .s17flow b,.story17 .s17cases b,.story17 .s17cases small{display:block}
    .story17 .s17flow>span{align-self:center;color:var(--teal);font-size:21px}
    .story17 details{margin-top:8px;border:1px solid var(--line);border-radius:10px;background:white}
    .story17 summary{padding:12px;cursor:pointer;font-weight:550;display:list-item}
    .story17 summary:hover,.story17 details[open]>summary{background:#f3f8f7;border-radius:10px}
    .story17 summary small{display:inline-block;margin-left:12px}
    .story17 .s17body{padding:0 16px 14px}
    .story17 .s17body>p:first-child,.story17 button{margin-top:10px}
    .story17 button{color:var(--teal)}
    .story17 .s17yes,.story17 .s17no{display:inline-block;color:var(--teal);margin:0 7px;font-size:14px}
    .story17 .s17no{color:#963c2b}
    .story17 .s17num{display:block;font-size:21px;letter-spacing:-.3px;margin:5px 0}
    .story17 .s17call{margin:14px 0;background:#fff5e9;border-left:4px solid #b06629;padding:12px 16px}
    @media(max-width:730px){
      .story17 .s17pair,.story17 .s17cases{grid-template-columns:1fr;gap:8px}
      .story17 .s17flow{flex-direction:column;gap:2px}
      .story17 .s17flow>span{line-height:1}
      .story17 .s17flow>span:not(:first-of-type),.story17 section:first-of-type .s17flow>span,.story17 section:last-of-type .s17flow>span{transform:rotate(90deg)}
      .story17 .s17body .s17pair span{display:block}
      .story17 summary small{display:block;margin-left:20px}
    }
  </style>
  <div class="s17label">W17 &nbsp; / &nbsp; A → R &nbsp; · &nbsp; 12 道题</div>
  <h1>多覆盖了 3 个要点，为什么引用支持率却下降了？</h1>
  <p>A 是原来的写法。R 在动笔前先把问题、研究结果和适用条件连起来。两版拿到相同的初始材料，最后写出的句子和选用的引文却不同。</p>
  <div class="s17pair">
  ${metric('Coverage · 按要点','题目要求的内容，答全了吗？',26,48,29,48,'每题预先列出 4 个要点。两位评审都认可才得 1 分，可以把同一答案里的几句话合起来看。')}
  ${metric('Citation support · 按句子','这一句的引文，能支持整句话吗？',59,62,49,55,'Qwen 逐句核对该句附带的原文。只有 full 计入分子。答案变短，分母也跟着变，漏答本身不算一句。')}
  </div>
  <section>
    ${heading('01 &nbsp; / &nbsp; Graph','一个数字，要连上哪些条件才读得懂？')}
    <p>拿 Q8 的一项卒中试验来说。单看“44.2% 对 37.7%”，你很难知道谁在和谁比，过了多久，又是怎样算出这个比例的。图里的每个点是一段题意或原文，一条连线表示写这项结果时要一起看的信息。</p>
    ${flow([['题目问什么','2021 年那项在 6 小时内随机分组的试验'],['结果 · #a7','功能结局良好的比例为 44.2% 对 37.7%'],['和谁比 · #a1','6 小时内分组，血管内治疗对标准内科治疗'],['怎样算 · #a2','90 天时，改良 Rankin 量表得分为 0 至 3']], ['→','＋','＋'])}
    <p class="s17note">上面按阅读顺序展开 #4 question_links 的一组关联。#a7、#a1 和 #a2 是同一篇论文（PMID 34010530）的摘要片段。结果直接关联两条条件，6 小时是分组窗口，90 天是评估时间。</p>
    <details><summary>图在什么时候用？为什么不能把多出的分都归给连线？</summary>
      <div class="s17body"><p>W16 的 C、D 在答案写好后整理研究和结果，D 再让规划器列出待补信息。W17 的 R 在第一稿之前和逐篇读论文时都提供原文关联。写作前的关联保留了 23/77 条，逐篇阅读时保留了 42/102 条。合计 65/179 条，未逐条记录拒绝原因。</p>
      <p>Q8 真正新增的分来自另一项 <b>12 小时</b>试验。#4 留下的关联只有上面的 6 小时试验。后面还有回看、改写、比较和筛选，每一步都可能改变答案。这里能追踪一句话何时出现，无法单独测出某条连线的作用。</p>
      ${go('16/6/D/graph','W16 · 看写完后的图')} ${go('17/8/R/claim','W17 · 找回 12 小时条件')}</div>
    </details>
  </section>
  <section>
    ${heading('02 &nbsp; / &nbsp; Coverage','新增 5 个，丢了 2 个，净增 3 个')}
    <p>两位同模型家族的 AI 评审分别盲读，评审时看不到版本身份。每个要点各投一票。比如 4.1 代表第 4 题的第 1 个要点，S1 代表该版本最终答案的第 1 句。</p>
    ${flow([['评审一','29 → 29 票 · 新认可 3 个，也撤回了 3 个'],['评审二','28 → 30 票 · 新认可 5 个，撤回了 3 个'],['两票都认可','26 → 29 分 · 两人认可的要点重合得更多了']], ['∩','→'])}
    <p><b>点开任一行，看看两位评审分别读了哪几句。</b>5 个新增要点中，3 个在 A 已有一票。按整题计，4 题升分、7 题持平、1 题降分。</p>
    ${changes.map(flip).join('')}
    <details><summary>另有 3 个要点变了票，得分仍是 0</summary>
      <div class="s17body"><p>4.3 失去评审二的一票，12.4 失去评审一的一票，12.2 得到评审二的一票。三个要点都没凑齐两票。两人意见不一致的要点从 5 个降到 1 个。</p>
      ${go('17/4/R/coverage','Q4 · 查票')} ${go('17/12/R/coverage','Q12 · 查票')}</div>
    </details>
  </section>
  <section>
    ${heading('03 &nbsp; / &nbsp; Citation support','新增得分用到的句子，全都获充分支持')}
    <p>把两种评分叠起来看。若再要求每位评审至少有一组用来给分的句子全部获 full，A 有 25 个要点达标，R 有 28 个。逐句看，部分支持的句子却从 3 句增至 6 句。它们分布在哪里？</p>
    <div class="s17cases">${cases.map(([kind,qs,a,r,part,why]) =>
      `<div><b>${kind}</b><small>${qs}</small><strong class="s17num">${a} → ${r}</strong>部分支持 &nbsp; ${part} 句<p>${why}</p></div>`).join('')}</div>
    <p class="s17note">大号分数表示充分支持句数 / 实际句数。部分支持净增的 3 句都在覆盖不变的 7 题中。总句数还少了 7 句，两个因素共同影响比例。分组可以解释这次统计变化，无法证明一种写法必然降低支持率。</p>
    ${go('17/8/R/final','Q8 · 同一批引文为何判分不同')} ${go('17/7/R/final','Q7 · 看 S3')} ${go('17/10/R/final','Q10 · 看 S5')} ${go('17/5/R/recheck','Q5 · 为什么变成空白')}
  </section>
  <section>
    ${heading('04 &nbsp; / &nbsp; Q11 · R · S2','同一篇论文，少引了一行')}
    <p>Q11 两版都得 4/4，充分支持率却从 5/5 降到 5/6。R 多出一句重复交代遗传结果的话，争议集中在一个修饰词上。</p>
    <div class="s17call" lang="en">One <b>Nanog-selected</b> iPS cell clone contributed to the next generation through the germ line.</div>
    <p>这句话说，有一个<b>按 Nanog 表达筛选</b>的细胞克隆通过生殖系传给了下一代。原文中，“传给下一代”和“按什么筛选”写在两处。</p>
    ${flow([['#77 · locate_result','回看 PMID 17554338，找到 #a4、#a1、#a2 三段。'],['#79 · check_sentence','改写后的句子只带 #a4、#a1。内部检查判为 supported。'],['#176 · scope_merge','保留这句话和两段引文，成为 S2。独立的 Qwen 复核给出 partial。']])}
    <details open><summary>逐行对照 S2 的引文</summary><div class="s17body">
      <p><b>#a4 · 引用了</b>　“seven Nanog iPS cell clones, with one clone being transmitted through the germ line” 支持克隆数量和遗传结果。</p>
      <p><b>#a1 · 引用了</b>　“hereafter called Fbx15 iPS cells” 讲的是 Fbx15 细胞，没说明如何按 Nanog 表达筛选。</p>
      <p><b>#a2 · 只在 S1 引用</b>　“selection for Nanog expression results in germline-competent iPS cells” 明确写出筛选条件。S2 到 #79 时已经少了这一行。</p>
      <p>两位评审只凭 S1 就给了 11.1 这一分。Qwen 单独核查 S2 时看不到 S1 的引文，因此认为筛选条件缺少依据。补回 #a2 是可测试的改法，尚未重新评分。</p>
      ${go('17/11/R/claim','看回查和改写')} ${go('17/11/R/final','对照 S1 与 S2')} ${go('17/11/R/coverage','看 11.1 的投票')}</div>
    </details>
  </section>
  <section>
    ${heading('05 &nbsp; / &nbsp; Trace','信息是在检索、写作还是核验时丢的？')}
    <p>先把 48 个评分点放在一旁，追踪每个参考事实标出的原文行。同一事实可能需要好几行，下面只统计该环节凑齐全部指定行的事实数。再看答案有没有把条件写清楚。</p>
    ${flow([['Initial Retrieval','两组都检到 27 篇指定论文。每题 36 个首批片段，合计 432 个，内容和顺序完全相同。'],['Draft Writer','两组首批各有 22/48 个要点的指定原文行。11 题的初稿发生变化，11 题的扩检查询也有变化。'],['Report Reader','合并逐篇阅读的输入，能凑齐指定原文的要点从 41/48 增到 43/48。'],['Final Citations','只看答案实际附带的引文，能凑齐指定原文的要点从 34/48 降到 31/48。']])}
    <p class="s17note">各步可以重新找回原文。换一处引文也可能充分支持答案，引用指定行也可能遗漏条件。上面的数字衡量原文是否出现，覆盖分还要看答案表达和两位评审的判断。</p>
    <div class="s17cases">
      <div><b>Q3 · 写过又删掉</b><p>新稿 #43 已有 5% 阈值。#88 放弃这条候选。重读后 #97 要求人群定义的 5% 也出现在结果行，挡住了补写。后来风险比回来了，阈值仍然缺失。</p>${go('17/3/R/claim','追踪候选 A6')}</div>
      <div><b>Q9 · 没有生成可修复的句子</b><p>显著性和对照信息分散在相邻两行。A 在逐篇阅读后修复了候选。R 的 #68 没有提出相应候选，同文修复没有触发。后续比较句只保留了部分信息。</p>${go('17/9/R/report','查看两组的逐篇阅读')}</div>
      <div><b>Q5 · 补回后又被删除</b><p>两句分别说诊室血压和动态血压。范围检查要求每句也回答另一部分。#171、#176 同意补回，#177、#178 再次否决。最终空答，两组覆盖分都为零。</p>${go('17/5/R/recheck','看两次否决')}</div>
    </div>
    <p class="s17call">4 道有新增得分点的题中，Q4、Q9、Q12 在首次写作前没有保留下来的关联，Q8 只关联了另一项试验。R 还改了提示和逐篇阅读时提供的信息。仅凭这次记录，无法把收益归给第一次建图，也无法断言是图让 Writer 漏掉了条件。</p>
    <p class="s17note">只看得分发生变化的 5 道题，4 胜 1 负。假设两版机会相同，5 次中至少 4 次偏向任一方的概率是 37.5%（双侧符号检验）。样本还不足以断言方法能稳定提升。</p>
  </section>
  <p class="s17note" style="margin:18px 4px">W17 预设主比较是 B 与 A。这里用 R 与 A 看生成过程，B 在 R 之后做的 6 次跨文核验都没有定论，答案未变。样本只有 12 题，评分来自 AI，尚无专家复核。R 还多用了约 14% 的 token，并有一道空答。原实验保留默认方案。</p>
  </article>`
}
