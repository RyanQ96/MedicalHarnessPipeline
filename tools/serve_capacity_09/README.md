# 09 | A100 SGLang 合成容量试验（默认离线）

## 首选短筛查（独立入口，非全链前置条件）

00 可在冻结批结束并确认独占后选择是否做；**筛查和下方长试验都不是 Fast 全链的必经步骤**。只跑一个 Qwen 服务、一个 cap，默认不启动。CPU 核对（树根）：

```sh
python3 -IBS tools/serve_capacity_09/screen.py --cap 2
python3 -IBS tools/serve_capacity_09/test_screen.py -v
~/.conda/envs/sglang/bin/python -IBS tools/serve_capacity_09/screen.py --audit-tokens
```

- 安全首档 cap 2/10：1 短热身 → 4 短单路 → 4 短双路 → 1 长热身 → 2 长双路，**12 个请求含热身**。有余量依据时可单独选择 cap 4/20，同样前缀再加 8 短四路，**一次启动共 20 个请求含热身**。不重复启动 2 和 4，不自动升级，均无重试。计数指探针发起的 chat 请求，不含 guard 的 GET 或 SGLang 内部初始化。默认保留 2048 MiB 最低空闲和所有 guard/服务身份、配置、使用量、grammar、关闭及封存校验。
- 仅 CPU `tokenizers 0.23.2`，pin `5f9e4d4901a92b997e463c1f46055088b6cca5ca61a6522d1b9f64c4bb81cb42`，对实际种子生成的所有 user 文本计数，无截断、无 padding、无 special tokens。两档短输入 **569–572** tokens（9/17 条）、长输入 **12059–12060**（各 3 条）；另留 256 个模板 token 仍在计划内。长版 cap4 全 241 条也已离线核对：短 567–573、中 2755–2761、长 12056–12061、edge 29059。**256 是预留，不是实测模板开销**；仍以运行时带 chat template 的 usage 为准，超限停。短版执行前自动再核 tokenizer 和范围。
- 仅未来：满足下方相同资源/授权条件后，使用 `~/MedicalHarness/.venv/bin/python -IB tools/serve_capacity_09/screen.py` 显式追加 `--cap 2 --execute-screen --confirm-exclusive 00-cleared-qwen-screen-2`。一次启动选择 4 时两处 2 同换为 4，需再次确认 4 档配额。长版确认串不能启动短版，反之亦然。`screen` 是小样本分组，`steady` 为空。短输入每档必须在调度器采样中看到相应批宽，否则停止，不把 HTTP 重叠判为成功。双长仅检查适配、记录批宽，不保证能同时 decode。
- 筛查只看实际 cap、语法/停止、空闲、批宽、单次墙钟、有效 rps、tok/s、p50 和 TTFT；同形短输入比较 `rps_vs_width_1`，宽度首次 JIT、填充和排空也在内。**不报 P95 或稳定吞吐**，不证明 32K 边界、4 长同驻留、持续负载、跨模型、与 MedCPT 同跑、评测质量、业务请求数或 ≤60 秒/题。需要这些证据再单独安排对应验证；不要仅因小样本批宽观测不足就自动复跑。

## 后续可选长试验（`probe.py`，非默认启动）

交给 00。只动服务配置，不改业务调用、跨题并行、模型、模板策略或现有 guard。**没有 GPU 结果。** 首选 Qwen 单服务在 0 号卡，一次启动固定 `--max-running-requests 4 --max-mamba-cache-size 20`，在同一进程里依次给 1、2、4 条客户端流。1 是相同资源配置下的串行控制，**不是**旧 1/8 服务；要隔离静态池变化需另行批准 `--cap 1`。第一步若只需最小变更则为 2/10。保留 GPT 单独在 1 号卡的配置，不把它和 Qwen 塞到一张卡。可由 00 在独立授权的两张空卡上分别启动两角色，互不借用已有服务；该探针不执行 Local/Whole 或 MedCPT。单 Qwen + 另一卡 MedCPT 的端到端成本仍计两卡。

## 现在可做（仅 CPU）

在 24554 的 `~/MedHarnessCompute/fast-serve-09`，base `6b5c4c1`：

```sh
python3 -IBS tools/serve_capacity_09/probe.py --audit
python3 -IBS tools/serve_capacity_09/test_probe.py -v
python3 -IBS tools/serve_capacity_09/probe.py --role qwen --cap 4
```

无参数只打印全部 8 个 arm；`--audit` 仅读 D=`~/MedHarnessCompute` 的 `a100_service_guard.py` 字节、`a100-models/{qwen,gpt}/config.json`、已披露 `scope-devA-1223/data/fresh-five-01/boot.json` 的角色与 argv、conda 的 15 个 SGLang 源文件。对完整 argv 做 SHA-256 比较，只允许原地替换下表值。不导入 guard（其顶层会验权重）、torch 或 SGLang，不连接服务，不用业务数据、历史输出、模型推理文本或 tokenizer。单测使用内存假 SSE、假守护对象和合成内容，不开监听。审计不能证明服务解释器和 conda 相同，实际启动前会再比对该解释器找到的包。

## 配额和配置差异

按 `serve_check.py:22-23` 和实际 boot 保留：单卡 TP1；Qwen/GPT 静态比例 0.93/0.80；context 32768、共享 `max-total-tokens=33792`、chunked prefill 2048；Attention/MoE 均 triton；禁 decode/prefill graph 和 FlashInfer autotune；保留 constrained JSON whitespace 限制、qwen3/gpt-oss parser。端口和本地权重路径仅由 guard 决定。`local_smoke.py` 的小随机 BF16 不能证明真实 GPT 的量化执行路径。既往 B200 的 98304、64 槽、graph 8 不迁移。

| 启动 cap | Qwen max-running / max-mamba | Qwen 相对原池增量估计 | GPT max-running（唯一变化项） | 同 boot 客户端宽度 |
|---|---|---:|---:|---|
|1|1 / 8|0|1|1|
|2|2 / 10|122.8 MiB|2|1→2|
|4|4 / 20|736.9 MiB|4|1→2→4|
|8|8 / 40|1965 MiB|8|1→2→4→8；仅 4 通过、余量复核后|

依据：`~/.conda/envs/sglang/lib/python3.12/site-packages/sglang/_version.py:21` 为 1.0.0，以下路径相对其 `srt/`。`source.sha256` 固定核对的版本与关键实现，不是对所有依赖的证明。格式来自配置，未读权重张量。

- **Qwen3.5-35B-A3B**：`Qwen3_5MoeForConditionalGeneration`，文本 BF16，无量化声明；40 层中 10 full + 30 linear；256 专家、top-8，激活约 3B 不等于只加载 3B。`arg_groups/fields/exec_.py:592,631`、`fields/schedule.py:203` 和 `arg_groups/overrides.py:409-503`（fields 均在 arg_groups 下）：默认 Triton linear + overlap + radix → auto extra_buffer。`environ.py:1958` skip-decode-lock 默认 false；`mem_cache/kv_cache_configurator.py:3326-3437`、`mem_cache/allocation_sizing.py:22-30`：每请求基础 3 加 ping-pong 2，`floor(8/5)=1`，**单改并发值会被截断**。不靠关闭 radix、降低 SSM 精度或改 overlap 来省槽。`configs/mamba_utils.py:48-105,195-245`，按 TP1 估算每槽 `30×(32×128×128×4 + (2×16×128+32×128)×3×2)` = 61.40625 MiB（FP32 SSM、BF16 conv）。仅为增量，底层另有 sentinel、临时张量、缓存及分配器开销。20 槽为当前源码公式的下限，不保证所有 prefix 分布安全。
- **GPT-OSS-20B**：`GptOssForCausalLM`，配置为 MXFP4 experts，attention/router/embedding/head 排除；32 专家、top-4。`arg_groups/model_overrides/gpt_oss.py:23-75`、`layers/quantization/mxfp4.py:325,636-651,1102-1112`：SM80 可走 Triton，载入将相应专家解到 BF16，不能按打包 4-bit 预算显存。该 MXFP4 Marlin 要 SM90+，FlashInfer MXFP4 自动分支限 SM90/100/120，不能拿 FA3、SM100 TRTLLM 或原生 FP4 当 A100 捷径。Qwen 保持已有 Triton 路线（`arg_groups/model_overrides/qwen3_5.py:24-35`）。
- **KV**：按 2-byte KV，Qwen `10×2(K,V)×2×256×2`=20 KiB/token，33792 约 660 MiB；GPT 12 full + 12 sliding（窗口 128），每组 `12×2×8×64×2`=24 KiB/token，按 `arg_groups/fields/schedule.py:160-172` 默认 SWA/full 0.8、`model_executor/pool_configurator.py:1009-1043,1106-1135`，两池合约 1426 MiB（未计对齐；全层等长是 1584 MiB）。SWA 不等于只留 128 个 token 总计。`mem_cache/kv_cache_configurator.py:3365-3381` 先取 profile 与上界的较小值，再考虑对齐；**33792 是总上限，绝非每请求额度**。启动必须从 `managers/scheduler.py:1345-1354` 数值日志确认有效 token、chunk、并发、context 四项完全相符；缺日志或被 clamp 就停。
- **余量**：0.93/0.80 不是进程硬上限。按名义 81920 MiB，静态预算外约 5734/16384 MiB；后者再留 MedCPT 13%（向上取整 10650 MiB）仅余约 5734 MiB，且不含激活、编译、碎片、其他 CUDA 开销。独立探针要求加载后及请求期采样空闲 ≥2048 / ≥12698 MiB（GPT 含额外 MedCPT 预留），这是止损策略而非 OOM 保证。隔约一秒及档间校验，不能宣称捕获瞬时峰值。原 guard 要求目标卡空闲，**不能挂到已有 MedCPT/模型上**。从较低 cap 晋级前，至少见到低档采样余量超过门槛加新增槽差值，仍不构成显存保证。

## 未来单次执行（现在禁止）

1. 00 确认冻结批已结束、资源已交接，有独占窗口和一次明确授权；先核上述离线检查与本地 commit。第一条速度路径为 Qwen；无批次、锁、端口或服务共用。先前启动的任何服务都不接管。若无 4 档余量依据，用最小 2/10 先测；不要用自动循环、重试或绕过 guard。
2. **仅未来**在该树使用 `~/MedicalHarness/.venv/bin/python -IB tools/serve_capacity_09/probe.py`，显式追加 `--role qwen --cap 4 --execute-one --confirm-exclusive 00-cleared-qwen-4`。口令是防误操作，不是授权来源。另一个 arm 须重新授权，role 和 cap 与确认串完全一致。无默认执行、外部 URL、任意 prompt、任意 CLI 透传或跨档重启。预检拒绝非 24554、非指定树/解释器、优化模式、源/guard/config/argv 漂移。若环境不一致，先离线重审，不跳过校验。
3. `a100_service_guard.py:21-82` 保持原封：使用其权重 pin、receipt、manifest、固定模型、独占 flock、SM80 空闲/UUID、双端口预绑、隔离离线环境、进程组、子树 listener/worker 身份、ready + `/v1/models`、关闭和封存。只旁读自己新建子进程的管道提取数字和错误类别，原 drain 仍判 ready。仅向此受护服务 loopback 发合成请求。身份漂移、OOM、KV retract、低余量、非 200、SSE/JSON/schema/usage/stop 错误、超时或短/中无法观察目标实际 batch：停止新增请求、收束在途请求、`finally` 仅关闭本次服务并复核权重、锁和空闲，再释放。进程启动前预检拒绝则不启动；启动阶段起在 stdout 给出私有 `/tmp/mh-synthetic09-*/receipt.json` 路径并封 SHA。`passed=false`、缺 receipt、未 `idle_verified` 或意外中断都不得自动续跑；由 00 先核对残留，不杀未知进程。硬杀/主机宕机不能保证 finally。

## 读数和放行

- 固定颜色词合成、早期不同随机种子，避免复用长前缀。非 Dev A 分布估计。单流先验短/中/长/近上限，再逐档一轮同宽预热和 24 个闭环请求（4 档一次共 216 个计时 + 25 个预热/检查）。短/中/长/edge 分别约 512/2700/12000/29000 词；用服务实际 usage 验 prompt 在 450–1024/2500–3200/11000–13500/27000–31000 tokens。输出预算 768 已计入所有 lane；预留至少 1024 池空间。输入范围是设计值（上述 CPU 实测仅覆盖指定 Qwen 原文，未测封装后长度或 GPT）；越界即停。1/2 宽做同质长输入；4/8 宽仅 1 条长 lane + 其余短，最坏分别 19644/26812；8 中为 31744；edge 仅串行。**不声称 4/8 条长请求能同时驻留**。
- `entrypoints/openai/{protocol.py,serving_chat.py}`：流式 chat，严格 `json_schema`，Qwen thinking off、GPT low。仅验证公开 JSON 对象、64 个整数枚举、无重复键、`stop`、usage 和 `[DONE]`；独立计 `exact`（复述一致度，不是科学质量）。无原始响应、推理内容、日志或业务题落盘。`ttft_s` 是第一个带正 completion 计数的 SSE choice 到达时间（客户端代理量，含排队/流式缓冲），`visible_s` 是首个非空公开 content；不冒充内核 TTFT。
- `cold_s`、`warm`、`steady`、总 `elapsed_s` 分开。比较同长度 `valid_rps`、`rps_vs_width_1`、prompt/completion tok/s、延迟与 TTFT p50/p95（nearest rank，24 个样本仅筛选）；整档 wall 含填充、排空及失败，`all_lanes_active` 另给最后一条 lane 起到首条结束期间的完成率，不等于服务实际 batch。`managers/scheduler_components/metrics_reporter.py:926-957` 的 decode `len(batch.reqs)` 默认每 40 步抽样，`decode_batch_hist` 为观测分布，未命中不宣称成功；混合组不算相对同质加速。检查 `errors`、`alarm`、`sampled_min_free_MiB`、各档完整性及 exact 回退。若短/中吞吐无提升或尾延迟/正确性恶化，不推广；保存较低通过档，再由 00 做相同负载复验。该试验不定义生产默认值。
- 这里只量合成请求，不是题目。**不能从请求吞吐、旧 B200 数字或并行倍数推断 ≤60 秒/题**。由 00 在真实分布式全链上另算从整批启动到全量有效导出墙钟 / 全部题数，报告冷启动、单题 latency、硬件/GPU 成本、失败回退、质量与冲突检出，不能丢弃失败题缩小分母。
