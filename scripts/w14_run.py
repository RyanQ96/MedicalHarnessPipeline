"""Nested pre-verification ablation on a shared first draft. Input contains questions only."""
from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from functools import wraps
import hashlib
import json
import random
from threading import Lock
import time
from unittest.mock import patch

from medharness import policy, prompts
from medharness.cli import load_config
from medharness.llm import LLM
from medharness.pipeline import Harness
from scripts.w12_run import questions
from scripts.w13_controls import arguments, batch, checked_save, preflight

ARMS = ("A", "B1", "B2", "C1", "C2", "D1", "D2", "E1", "E2")


@contextmanager
def share_checks(*, include_compose=False):
    """Reuse exact deterministic requests. By default run the Writer, including repeated B prompts.

    Preserve the original dictionary order because it can affect constrained decoding.
    Charge each logical path the same token usage it would pay without the shared result.
    """
    original = LLM.chat
    cache, lock, counts = {}, Lock(), Counter()

    @wraps(original)
    def chat(client, messages, schema=None, max_tokens=None, temperature=None, retries=4):
        temp = client.temperature if temperature is None else temperature
        if temp != 0 or (not include_compose and any(m.get("role") == "system" and
                            m["content"].startswith(prompts.COMPOSE_SYSTEM) for m in messages)):
            return original(client, messages, schema, max_tokens, temperature, retries)
        material = (client.url, client.model, client.seed, client.thinking, client.reasoning_effort,
                    temp, max_tokens or client.max_tokens, messages, schema)
        key = hashlib.sha256(json.dumps(material, ensure_ascii=False).encode()).digest()
        with lock:
            hit = cache.get(key)
            counts["reuse" if hit else "request"] += 1
        if hit:
            out, usage = deepcopy(hit)
            return out, dict(usage, replayed=True, seconds=0)
        out, usage = original(client, messages, schema, max_tokens, temperature, retries)
        if out is not None and usage.get("finish") == "stop":
            with lock:
                cache[key] = deepcopy((out, usage))
        return out, usage

    with patch.object(LLM, "chat", chat):
        yield counts


def record(s, n, action, prior_spans, prior_answer, hints, new_docs):
    event = next((e for e in reversed(s.events) if e["stage"] == "compose"), {})
    stopped = action["kind"] == "STOP"
    s.log("w14_step", time.time(), round=n, action=action["kind"], target=action.get("target") or "",
          new_docs=new_docs, new_spans=len(set(s.evidence) - set(prior_spans)),
          hints=bool(hints), prompt=0 if stopped else (event.get("usage") or {}).get("prompt", 0),
          changed=prior_answer != s.answer, draft=[a["text"] for a in s.answer],
          evidence=list(s.evidence))


def rewrite(h, state, n, memory):
    prior = deepcopy(state.answer)
    hints = h.compose(state, early_memory=memory)
    action = {"kind": "MEMORY_REWRITE" if memory else "REWRITE"}
    record(state, n, action, state.evidence, prior, hints, 0)


def acquire_pair(h, full, replay, n):
    """Pick and execute once on E. Transfer the same acquired state to D before recomposition."""
    start = time.time()
    mark, before = len(full.events), len(full.docs)
    spans = list(full.evidence)
    candidates = policy.propose(h, full)
    action = policy.s1(h, full, candidates)
    full.log("policy", start, candidates=candidates, chosen=action)
    stopped = action["kind"] == "STOP"
    if not stopped:
        policy.execute(h, full, action)
        h.select(full)
    # Only acquisition data comes from E. Keep D's own answer, usage, and memory history.
    shadow = deepcopy(full)
    shadow.events = replay.events + shadow.events[mark:]
    shadow.answer = replay.answer
    for state, memory in ((full, None), (shadow, False)):
        prior = deepcopy(state.answer)
        hints = False if stopped else h.compose(state, early_memory=memory)
        record(state, n, action, spans, prior, hints, len(full.docs) - before)
    return shadow, stopped


def branches(h, draft):
    yield "A", draft
    for prefix in "BC":
        state = deepcopy(draft)
        for n in (1, 2):
            rewrite(h, state, n, prefix == "C")
            yield f"{prefix}{n}", deepcopy(state)
    full, replay = deepcopy(draft), deepcopy(draft)
    stopped = False
    for n in (1, 2):
        if not stopped:
            replay, stopped = acquire_pair(h, full, replay, n)
        yield f"D{n}", deepcopy(replay)
        yield f"E{n}", deepcopy(full)


def experiment(h, item, out, configs):
    draft = h.draft(*item)
    states = list(branches(h, draft))
    # Do not preferentially prime the later shared checks on a particular arm.
    random.Random(item[0]).shuffle(states)
    rows = {}
    for arm, state in states:
        finished = h.finish_initial(*h.from_draft(state))
        rows[arm] = checked_save(out / arm, finished, configs[arm])
        print("saved", item[0], arm, flush=True)
    return rows


def main():
    args = arguments()
    cfg = load_config("configs/w12_candidate.toml")
    if cfg["policy"]["max_rounds"] != 0 or cfg["result_view"]["mode"] != "graph":
        raise ValueError("Unexpected baseline")
    preflight(cfg)
    h = Harness(cfg)
    configs = {a: dict(cfg, experiment=dict(arm=a, rounds=0 if a == "A" else int(a[1]),
                                            matched_actions=a.startswith("D"))) for a in ARMS}
    with share_checks() as counts:
        batch(args, questions(args.questions), configs, lambda item: experiment(h, item, args.out, configs))
    (args.out / "cache.json").write_text(json.dumps(counts))


if __name__ == "__main__":
    main()
