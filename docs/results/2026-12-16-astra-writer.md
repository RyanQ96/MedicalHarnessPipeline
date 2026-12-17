# SPARK Task 2 · 只替换 Writer 的配对实验

2026 年 12 月 16 日 · 6 道 Demo · 40 条本地参考事实

**Astra 在关键原文散落于同篇长上下文中时，能引全更多组证据。** 在 W4 实际检索窗口中，替换 Writer 只多覆盖一条事实。直接给精简原文后，两种模型都命中 7/40。现有数据支持优先研究普通检索结果的证据组织和多句综合。

## 原稿与核验后得分

每组均为 6 道题。千问列按两个独立生成批次排列。原稿使用相同 Writer 解析与导出代码，未经句级核验。完整引用按每题全部引用的并集统计。宏 GNF1 即先按题计算引用支持下的事实匹配精确率与召回率的调和平均，再对 6 道题等权平均。

| 输入 | Writer | 原稿命中 /40 | 原稿完整引用 /可见证据组 | 原稿获支持陈述 /总陈述 | 原稿宏 GNF1 | 核验后命中 /40 | 核验后宏 GNF1 |
|---|---|---:|---:|---:|---:|---:|---:|
| A 普通检索 | Astra | 5 | 10/14 | 56/63 | 0.0985 | 5 | 0.1027 |
| A 普通检索 | 千问 | 4、4 | 4/14、6/14 | 55/66、56/68 | 0.0764、0.0755 | 4、4 | 0.0795、0.0847 |
| G 同篇长上下文 | Astra | 7 | 16/21 | 55/60 | 0.1577 | 7 | 0.1657 |
| G 同篇长上下文 | 千问 | 2、3 | 5/21、6/21 | 58/66、62/66 | 0.0392、0.0588 | 2、2 | 0.0417、0.0417 |
| C 精简原文 | Astra | 7 | 19/21 | 36/38 | 0.1891 | 7 | 0.2043 |
| C 精简原文 | 千问 | 7、7 | 19/21、19/21 | 56/61、55/60 | 0.1452、0.1427 | 7、7 | 0.1515、0.1503 |

A 固定 W4 v12 的最后写作窗口，关闭针对前一稿的回填。G 和 C 使用事先定位的直接相关原文，论文相同、关键句顺序相同，G 增加同篇其他内容。后两者使用了参考标注辅助选材，仅供诊断。40 条中只有 21 条有预先定位的直接证据组。A 完整提供其中 14 组。每题中已定位的若干证据组可能共享原文。

## 对结果的解释

- G 组 Astra 的 7 条命中中 4 条来自 Q6，一半以上的命中集中在一道题。Astra 在 Q2 和 Q3 都没有得分。千问在 G 的一份原稿命中了 Q1 n4，核验后丢失。这些差距不能直接外推。
- G 的 40 个预先定位原句中，Astra 引用了 32 个，千问为 23 和 21 个。按每题同篇同文去重后，Astra 共引 138 句，千问分别为 97 和 94 句。预先标注原文占比依次为 23.2%、23.7%、22.3%。标注外的引文也可能有用。更多引文可以提高整组引齐的机会，实验没有固定实际引用总量。
- C 的 Astra 原稿共 34 句，千问 57 和 56 句。Q4 只给两句证据时，Astra 用一句概括 Guo 等的两个巨噬细胞类型，千问每轮均写了十句。在相同覆盖下，Astra 的宏 GNF1 较高。G 和 C 的 Astra 总分相同，其中 6 条命中相同。
- C 的 Q1，Astra 明确写出 BTK 和 PLCG2 突变、耐药与复发，Judge 二审以缺少“获得性”限定否决两条。在 G 的 Q3，Astra 写出术前治疗逆转肿瘤内皮无反应，Judge 二审因术前这一限定不予计分。适用范围和评分合理性仍需复核。v2 对同一论文会合并全答案中的引文，所给支持率不能替代逐句医学审查。

## 盲测与限制

使用 gpt-6.3-astra 子代理，18 个题目与条件组合分别从无父对话的上下文启动。每次只交付一份请求及读写文件的操作要求。未提供研究假设、目标事实、评分方法、其他回答或历史成绩。用原 focus.compose 经文件适配器捕获 system、user、按序证据、输出 schema 和 2048 token 上限。18 份输入均与两轮千问记录重建的请求哈希一致。所有返回均为符合结构要求的 JSON，引用编号在相应窗口内，解析无丢句。

千问 Writer 为 Qwen3.5-35B-A3B。Astra 通过子代理读取文本，无法完全重现本地 SGLang 的系统环境、采样参数、强制 JSON 解码和推理预算。未比较成本。Astra 每项一轮，千问每项两轮。两者数据均按相同的 GPT-OSS-20B 核验流程和 Qwen3-30B-A3B-Instruct-2507 Judge v2 重新对照，协议 296b90300667bd42。千问沿用已存的核验后答案。每条件内对相同评分请求复用判断。没有向医学专家发送材料或提交比赛。

## 复现

原有 W4 和 Oracle 检查点、本地索引与服务可用时运行。第一步生成匿名子目录。逐个隔离投递 request.txt，返回对象存成同目录下的 response.json。文件名与题目对照表仅供实验端使用。代码不依赖特定子代理工具。

```bash
mkdir -p data/replay-writer
.venv/bin/python -m scripts.paired_writer data/oracle/run1 data/replay-writer/packets data/replay-writer/key.json
# 在单独的上下文中完成每个请求后执行其余命令
for arm in G A C; do
  .venv/bin/python -m scripts.paired_writer data/oracle/run1 data/replay-writer/packets data/replay-writer/key.json --compare "$arm" --out data/replay-writer/eval --model gpt-6.3-astra --paired data/oracle/run2
  .venv/bin/python -m scripts.oracle_score data/replay-writer/eval --arms "${arm}"-{model,base1,base2}-raw "${arm}"-{model,base1,base2}-verified
done
.venv/bin/python -m scripts.writer_comparison data/replay-writer/eval
.venv/bin/python -m unittest discover -s tests
```
