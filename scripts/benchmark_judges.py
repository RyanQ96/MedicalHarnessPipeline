"""Run the same blinded pairs or a separate whole-answer audit on a pinned local judge."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.client import HTTPConnection
from pathlib import Path

from medharness import calibration, context_judge, evaluate, strict
from medharness.evaluate import digest, read_jsonl


class LocalJudge:
    """Never save model scratch text. Keep effective decoding settings and token usage."""

    def __init__(self, port, model, revision, effort):
        if "Qwen4" in model:
            if effort not in ("off", "low", "high"):
                raise ValueError("Use an explicit Qwen4 effort")
        elif effort not in ("off", "on") or (model.endswith("Instruct-2507") and effort != "off"):
            raise ValueError("Unsupported effort for this checkpoint")
        self.port = port
        self.model = model
        self.effort = effort
        if Path(self.request("/model_info")["model_path"]).name != revision:
            raise ValueError("Wrong snapshot")
        self.settings = dict(model=model, revision=revision, effort=effort, seed=0, temperature=0,
                             budgets=[3072, 7168] if effort != "off" else [1024, 2048])

    def request(self, path, body=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=600)
        try:
            if body is None:
                conn.request("GET", path)
            else:
                conn.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
            reply = conn.getresponse()
            if reply.status != 200:
                raise RuntimeError(f"HTTP {reply.status}: {reply.read(300)!r}")
            return json.load(reply)
        finally:
            conn.close()

    def chat(self, messages, schema, max_tokens):
        template = {"enable_thinking": self.effort != "off"}
        if "Qwen4" in self.model:
            template["reasoning_effort"] = self.effort
        body = dict(model=self.model, messages=messages, temperature=0, seed=0,
                    chat_template_kwargs=template,
                    response_format=dict(type="json_schema", json_schema=dict(name="output", schema=schema)))
        # Preserve the closing token for SGLang's parser. Only the final field is decoded.
        if self.effort != "off":
            body["skip_special_tokens"] = False
        start = time.monotonic()
        usage = dict(prompt=0, completion=0, reasoning_chars=0, retries=0)
        for i, budget in enumerate(self.settings["budgets"]):
            body["max_tokens"] = max(budget, max_tokens)
            reply = self.request("/v1/chat/completions", body)
            if reply["model"] != self.model:
                raise ValueError("Unexpected served model")
            choice = reply["choices"][0]
            msg = choice["message"]
            usage["prompt"] += reply["usage"]["prompt_tokens"]
            usage["completion"] += reply["usage"]["completion_tokens"]
            usage["reasoning_chars"] += len(msg.get("reasoning_content") or msg.get("reasoning") or "")
            usage.update(retries=i, seconds=round(time.monotonic() - start, 3), finish=choice["finish_reason"])
            if usage["finish"] == "stop":
                if not msg.get("content"):
                    raise ValueError("Missing final answer. Check the reasoning parser.")
                result = json.loads(msg["content"])
                if self.effort == "off" and usage["reasoning_chars"]:
                    raise ValueError("Unexpected thinking while disabled")
                return result, usage
        raise ValueError("Truncated after retry")


def run_cached(path, tasks, signature, worker, workers):
    """Append completed items. Resume only on identical model, inputs, budgets and prompts."""
    if path.suffix != ".jsonl":
        raise ValueError("Use a .jsonl output path")
    path.parent.mkdir(parents=True, exist_ok=True)
    header = path.with_suffix(".manifest.json")
    expected = dict(**signature, items=len(tasks), inputs=digest(tasks))
    if header.exists():
        if json.loads(header.read_text()) != expected:
            raise ValueError("Stale result directory")
    else:
        if path.exists():
            raise ValueError("Unidentified cache")
        with header.open("x") as f:
            json.dump(expected, f, indent=2)
    done = read_jsonl(path) if path.exists() else []
    seen = {r["id"] for r in done}
    if len(seen) != len(done) or not seen.issubset(tasks):
        raise ValueError("Duplicate or unknown cached item")
    with path.open("a") as out, ThreadPoolExecutor(workers) as pool:
        futures = {pool.submit(worker, row): uid for uid, row in tasks.items() if uid not in seen}
        errors = []
        for future in as_completed(futures):
            uid = futures[future]
            try:
                result = future.result()
            except (ValueError, RuntimeError, OSError, KeyError, TypeError) as exc:
                if len(errors) < 4:
                    print(uid, type(exc).__name__, str(exc)[:200], flush=True)
                errors.append(uid)
                continue
            print(json.dumps(dict(result, id=uid), ensure_ascii=False), file=out, flush=True)
            seen.add(uid)
            if len(seen) % 25 == 0:
                print(path.name, len(seen), flush=True)
        if errors:
            raise ValueError(f"Missing {len(errors)} items in {path.name}. Resume with the same inputs.")
    print(path.name, len(seen), "complete", flush=True)


def index_rows(rows, key):
    table = {key(row): row for row in rows}
    if not table or len(table) != len(rows):
        raise ValueError("Empty or duplicate inputs")
    return table


def fixed_claims(answers, gold, cache):
    """Read v2 claim boundaries only. Never send previous review labels to the model."""
    by_id = index_rows(answers, lambda a: a["metadata"]["info_need_id"])
    tasks = {}
    for g in index_rows(gold, lambda r: r["qid"]).values():
        qid = g["qid"]
        answer = by_id[qid]
        old = json.loads((cache / f"{qid}.json").read_text())
        if old.get("answer_hash") != digest(answer) or old.get("gold_hash") != digest(g):
            raise ValueError("Stale v2 claim split")
        sentences = [next(iter(e.values())) for e in answer["sentences"]]
        refs = {str(r["reference_id"]): r for r in answer["references"]}
        for i, c in enumerate(old["claims"], 1):
            if type(c["sentence"]) is not int or not 1 <= c["sentence"] <= len(sentences):
                raise ValueError("Unknown sentence")
            claim = dict(text=c["text"], sentence=c["sentence"])
            tasks[f"{qid}/{i}"] = (g, claim, sentences, refs)
    return tasks


def replay_claim(llm, inputs):
    def ask(prompt, schema, max_tokens):
        return llm.chat([dict(role="system", content=evaluate.SYSTEM), dict(role="user", content=prompt)],
                        schema=schema, max_tokens=max_tokens)

    g, claim, sentences, refs = inputs
    item = dict(claim)
    usage = strict.assess(ask, [item], sentences, refs, g)
    return dict(qid=g["qid"], claim=item, usage=usage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--effort", choices=["off", "on", "low", "high"], required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=24)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pairs", type=Path)
    mode.add_argument("--answers", type=Path)
    parser.add_argument("--gold", type=Path, default=Path("eval/demo_gold_v2.jsonl"))
    parser.add_argument("--recheck", type=Path, help="recheck a complete v3 file for these answers")
    parser.add_argument("--fixed-v2", type=Path, help="Replay v2 matching and support using frozen splits")
    args = parser.parse_args()
    if args.fixed_v2 and (not args.answers or args.recheck):
        parser.error("--fixed-v2 requires --answers and excludes --recheck")
    if args.recheck and not args.answers:
        parser.error("--recheck requires --answers")
    llm = LocalJudge(args.port, args.model, args.revision, args.effort)
    if args.fixed_v2:
        tasks = fixed_claims(read_jsonl(args.answers), read_jsonl(args.gold), args.fixed_v2)
        protocol = digest([evaluate.SYSTEM, strict.MATCH, strict.SUPPORT, strict.SUPPORT_SCHEMA,
                           strict.CHECK, strict.CHECK_SCHEMA])
        run_cached(args.out, tasks, dict(settings=llm.settings, protocol=protocol),
                   lambda row: replay_claim(llm, row), args.workers)
    elif args.recheck:
        from medharness import recheck

        answers, gold, rows = map(read_jsonl, [args.answers, args.gold, args.recheck])
        tasks = recheck.tasks(answers, gold, rows)
        run_cached(args.out, tasks, dict(settings=llm.settings, protocol=recheck.PROTOCOL),
                   lambda row: calibration.review_one(llm, row), args.workers)
        summary = recheck.combine(answers, gold, rows, read_jsonl(args.out))
        args.out.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2))
    elif args.pairs:
        pairs = index_rows(read_jsonl(args.pairs), lambda r: r["id"])
        protocol = digest([calibration.RUBRIC, calibration.SCHEMA])
        run_cached(args.out, pairs, dict(settings=llm.settings, protocol=protocol),
                   lambda row: calibration.review_one(llm, row), args.workers)
    else:
        answers = index_rows(read_jsonl(args.answers), lambda a: a["metadata"]["info_need_id"])
        tasks = {}
        for g in index_rows(read_jsonl(args.gold), lambda g: g["qid"]).values():
            for n in g["nuggets"]:
                uid = g["qid"] + "/" + n["id"]
                if uid in tasks:
                    raise ValueError("Duplicate question/fact key")
                tasks[uid] = [answers[g["qid"]], dict(g, nuggets=[n])]
        run_cached(args.out, tasks, dict(settings=llm.settings, protocol=context_judge.PROTOCOL),
                   lambda row: context_judge.assess(llm, *row), args.workers)


if __name__ == "__main__":
    main()
