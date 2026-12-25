# 先完成常规阅读，再给遗漏的原报告一次机会

00 的独立复核显示旧版的空席和单效应量前提不成立。保留 3adbb371，下一版替换同一个默认关闭的 `report_reader.retain_clinical_report` 策略，删除点估计配对。需要原有 report_reader、claim_verification 和 scope_synthesis 路径。

**可用信号** 初次单轮 compose 通常还没有 result_memory。focus.compose 的提示只看当时的窗口。adaptive.reconcile 调用 claims.check 时先对初稿和改写的引用调用 result_memory.prepare，然后才可能 readback。readback 只有候选地址，补查不自动生成新提取。仅用首个 report_links/read/merge 以前成功的原文提取，重验 event.sources、PMID、摘要原句、quote 和字段偏移。不从后续研究图、判定、最终答案或草稿措辞补信号。

**选择** 保留原焦点池、既有初稿地址和人类原始试验约束。结局字段须有实质请求词，主题另由原文印证。以字段位置定位分号子句，只接受本子句明确的区间，允许 percent 写法，不跨结局借数。地址必须进入现有单篇窗口。合格项按报告去重，不依据数值、年份或文献顺序猜身份。

**唯一切点** scope_synthesis.prepare 先完成原八篇、study_expand、scope_selection 和原检查。至此才按已读和已选地址排重。只有一篇合格遗漏且候选池有空间时，按固定次序在最后单独调用一次原 _read_extra。原阅读和补充上限、名单、检查席位不变。沿用 report_read、report_check、study_map、eligible_candidates、scope_review、pick、revision/appeal 和 scope_merge。不重做首次 report_merge，不保送文字或保证入选。

**成本与证伪** 每题专用增量 0 或 1 篇，无新检索或提取。直接 1 次阅读、至多 5 次核验，可选 1 次问题链接，另计 1 次 study_map 和后续选择开销。缺前缀、地址错位、仅补查、跨句借区间、无请求、不可见、重复、并列或候选池已满均停止。用同一组合成输入对照完整名单、请求原文、核验拒绝和最终删除。若依赖未来事件、侵占原机会，或代码不能真实传到 scope 候选池，停止。真实触发与收益留待独立复核。
