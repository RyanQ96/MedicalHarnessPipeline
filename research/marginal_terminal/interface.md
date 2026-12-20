# ES7a public execution boundary (preparation only)

`requests.jsonl` contains shuffled records with exactly `id` (opaque correlation token) and `body` (the **only** fields for any future model call). `body` is an OpenAI-compatible chat-completion payload:

```text
model=Qwen/Qwen3.5-35B-A3B; seed=0; temperature=0.0; max_tokens=2048
chat_template_kwargs={enable_thinking:false}
messages=[{role:system,content:...},{role:user,content:...}]
response_format={type:json_schema,json_schema:{name:output,schema:...}}
```

Same first-compose prompt and sampling settings for all three arms. The schema requires 2–8 sentences, each with text and 1–6 legal evidence IDs. STOP does not mean an empty context or an empty answer. The appended source is exposed as exactly one additional permissible ID. No custom role verifier, selector, answer hint or hidden arm indicator is fed to the writer. Do not run retries or branch on response quality. No API endpoint or executor here.

`panel.json` is a **separate, private audit manifest**: case key, old trace and prefix identifiers, original E→span map, action definitions and immutable offsets, request IDs/body hashes, repeated exposure, costs and exclusions. `targets.json` contains the predeclared, question-derived local assessment need and eligibility filters, not a factual answer key. Neither file goes to the writer. Store future raw completions separately by opaque ID, with runtime/model revision, template and decoding provenance, finish status, usage and unchanged payload digest. Evaluate unblinded arms only after independent factual assessments. No prior W11 completion may stand in for STOP.

Exact permitted tokenizer directory: `/home/qiurui96/.cache/huggingface/hub/models--Qwen--Qwen3.5-35B-A3B/snapshots/2508b2437e382c605eb0fc52b83f5545960f6b4a`. Use `AutoTokenizer.from_pretrained` with `local_files_only=True, trust_remote_code=False`, `CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1`, no model loading or downloads. `apply_chat_template(messages, tokenize=True, add_generation_prompt=True, enable_thinking=False)` measures all message tokens including role wrappers. The separate JSON schema is constrained decoding metadata, not appended to the prompt. Character statistics also include serialized-body bytes. Serialization for hashes: UTF-8 JSON, sorted keys, no extra whitespace, non-ASCII preserved. Equal budget ceilings, not equal lengths. Submitted request count in this phase: zero.
