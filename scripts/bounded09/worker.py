"""Private CPU child. Only parent-created synthetic manifests and in-memory tile records."""

import os
from pathlib import Path
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as c


def answer(slot, stage, body, fault):
    # Stand-ins for generation. The unmodified V3 code still composes/validates its own requests,
    # performs attribution, routes the votes and checks the final export.
    text = "The quartz tiles are stored on the green rack."
    if stage == "plan":
        return dict(facets=["quartz storage"], queries=["rack storage"], min_year=None)
    if stage == "screen":
        return dict(reports=["D1"])
    if stage == "read":
        gap = (
            [
                dict(
                    kind="missing",
                    facet="F1",
                    need="additional rack inventory",
                    query="quartz auxiliary shelves",
                )
            ]
            if slot % 2 == 0
            else []
        )
        return dict(
            observations=[
                dict(
                    facet="F1",
                    outcome="storage",
                    comparison="green versus blue",
                    result=["S1"],
                    context=["S1"],
                    text=text,
                )
            ],
            search=gap,
        )
    if stage == "supplement":
        return dict(observations=[])
    if stage == "write":
        return dict(sentences=[dict(uses=["U1"], text=text)])
    if stage == "local":
        return {k: "ok" for k in body["response_format"]["json_schema"]["schema"]["properties"]}
    c.need(stage == "whole", "toy_stage")
    return dict(
        decisions={"W1": "keep"}, residual="unsafe" if slot == 0 and fault == "empty" else "safe"
    )


class Link:
    def __init__(self, m, receipt):
        self.m = m
        self.h = c.pin(m.spec())
        self.lock = threading.Lock()
        self.ack = 0
        self.denied = False
        self.receipt = receipt
        self.released = threading.Event()
        self.first_started = threading.Event()
        self.target = min(m.n - 1, 6)

    def exchange(self, op, item, **kwargs):
        with self.lock:
            if self.denied:
                raise OSError("latched")
            try:
                f = dict(op=op, item=item, manifest=self.h, run=self.m.run, seq=self.ack, **kwargs)
                sys.stdout.buffer.write(c.encode(f) + b"\n")
                sys.stdout.buffer.flush()
                reply = c.parse(sys.stdin.buffer.readline(4097))
                if reply != {"seq": self.ack, "grant": c.pin(f)}:
                    raise OSError("refused")
                self.ack += 1
            except BaseException:
                self.denied = True
                self.released.set()
                raise

    def __call__(self, ticket, raw):
        m = self.m
        slot = m.ids.index(ticket.qid)
        item = c.fields(ticket, raw)
        stage = item["stage"]
        if m.fault == "skipped" and ticket.index == 1:
            item = dict(item, ordinal=2)
        self.exchange("permit", item)
        if m.fault == "duplicate" and ticket.index == 1:
            self.exchange("permit", item)
        if m.fault == "crash" and ticket.index == 1:
            os._exit(7)
        if m.fault == "loss" and ticket.index == 1:
            self.exchange("transport_lost", item)
            raise OSError("loss")
        data = answer(slot, stage, c.parse(raw), m.fault)
        prompt = len(raw) // 8 + 1
        tokens = len(c.encode(data)) // 6 + 1
        if m.fault == "usage" and ticket.index == 1:
            tokens = item["cap"] + 1
        self.exchange(
            "complete",
            item,
            prompt=prompt,
            completion=tokens,
            stop=True,
            value=c.sha(c.encode(data)),
        )
        if slot == self.target and stage == "whole":
            self.released.set()
        response = dict(
            id="toy-" + ticket.key,
            model=c.MODEL,
            usage=dict(prompt_tokens=prompt, completion_tokens=tokens),
            choices=[
                dict(
                    message=dict(role="assistant", content=c.encode(data).decode()),
                    finish_reason="stop",
                )
            ],
        )
        return self.receipt(ticket, 200, c.encode(response))


def run():
    c.local_only()
    c.need(len(sys.argv) == 1, "child")
    req = c.parse(sys.stdin.buffer.readline(65537))
    m = c.Manifest.load(req["manifest"])
    out = Path.cwd()
    c.need(
        os.getppid() == req["parent"]
        and out.parent == c.HERE / ".runs"
        and out.name == m.run
        and c.sha((out / "manifest.json").read_bytes()) == req["manifest_sha"]
        and c.pin(c.parse((out / "manifest.json").read_bytes())) == c.pin(m.spec()),
        "child_binding",
    )
    from scripts.batch04 import runner, dispatch
    from scripts.batch04.runtime import fast_core

    c.need(
        fast_core.CAP == c.CAP
        and fast_core.MAXIMUM == 3584
        and tuple(dispatch.FAST_STAGES) == c.STAGES,
        "source_contract",
    )
    link = Link(m, dispatch.Receipt)

    class Tiles(runner.Harness):
        def __init__(self, cfg):
            self.cfg = cfg

        def retrieve(self, s, queries, tag, rrf_k=60):
            rid = len(s.rounds)
            s.rounds.append(dict(queries=queries, tag=tag))
            key = "TOY" + s.qid + str(rid)
            s.docs[key] = dict(
                key=key,
                pmid=key,
                pmcid=None,
                year=2020,
                authors=[],
                title="Quartz tile warehouse",
                abstract="The quartz tiles are stored on the green rack.",
                passages={},
                rounds={str(rid): 1.0},
                pub_types=[],
            )

        def run(self, qid, question, *, fast_backend):
            # An adversarial tail without occupying a model slot: 0 waits for a later worker to
            # reach Whole. For N>6 that worker cannot start unless the real runner refills.
            slot = m.ids.index(qid)
            if slot == 0 and m.n > 1 and m.fault in ("none", "empty"):
                c.need(
                    link.released.wait(
                        timeout=min(10, max(0, (m.expires - time.monotonic_ns()) / c.NS))
                    ),
                    "no_refill",
                )
            try:
                return super().run(qid, question, fast_backend=fast_backend)
            finally:
                if slot == link.target:
                    link.released.set()

    start = time.monotonic_ns()
    cfg = c.config()
    result = runner.execute(
        cfg,
        list(m.rows),
        out / "batch",
        runner.limits(workers=6, qwen=4, verifier=1, queue=32, wait_s=900, budget=7),
        link,
        factory=Tiles,
        origin=m.origin_ns / c.NS,
        runner_start=start / c.NS,
        external_start=True,
    )
    c.need(
        result["mode"] == "synthetic"
        and result["within_60s"] is None
        and not {"torch", "sglang"} & set(sys.modules),
        "cpu_only",
    )
    import resource

    c.seal(
        out / "child.json",
        dict(
            run=m.run,
            manifest=link.h,
            runner_ns=start,
            done_ns=time.monotonic_ns(),
            acks=link.ack,
            denied=link.denied,
            worker_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        ),
    )


if __name__ == "__main__":
    run()
