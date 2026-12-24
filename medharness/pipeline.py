"""Harness core: per-question State, the S0 stages, and the action loop that S1/S2 policies plug into.

plan -> retrieve (BM25 over PubMed + PMC passages; RRF per ranking, scores kept per round) -> select sentence
spans -> compose (LLM, cites span IDs) -> [policy actions -> select -> compose]* -> verify -> export.
Every stage logs its cost and outputs to State.events, which is the trace used for research.
"""
import copy
import math
import re
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import index, policy, prompts
from .corpus import sentences
from .llm import LLM


@dataclass
class State:
    qid: str
    question: str
    plan: dict = field(default_factory=dict)
    docs: dict = field(default_factory=dict)      # article key -> doc fields + passages + per-round fused scores
    rounds: list = field(default_factory=list)    # retrieval rounds {"tag", "queries"}; doc["rounds"][str(i)] = score
    spans: dict = field(default_factory=dict)     # span id -> {id, key, view, section, text}
    evidence: list = field(default_factory=list)  # span ids shown to the writer, in display order
    answer: list = field(default_factory=list)    # [{"text", "spans"}]
    done: list = field(default_factory=list)      # executed action signatures
    events: list = field(default_factory=list)

    def log(self, stage, t0, usage=None, **detail):
        self.events.append(dict(stage=stage, seconds=round(time.time() - t0, 3), usage=usage, **detail))

    def cost(self):
        u = [e["usage"] for e in self.events if e.get("usage")]
        return dict(llm_calls=len(u), prompt_tokens=sum(x["prompt"] for x in u),
                    completion_tokens=sum(x["completion"] for x in u),
                    llm_seconds=round(sum(x["seconds"] for x in u), 2),
                    seconds=round(sum(e["seconds"] for e in self.events), 2))

    def to_json(self):
        return asdict(self)


# ---------------------------------------------------------------- lexical helpers
def stem(w):
    for suf in ("ations", "ation", "ings", "ing", "edly", "ed", "ies", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)] + ("y" if suf == "ies" else "")
    return w


def stems(text):
    return [stem(t) for t in index.terms(text)]


def _evidence_ids(raw):
    out = []
    for e in raw:
        m = re.search(r"\d+", str(e))
        if m and f"E{m.group()}" not in out:
            out.append(f"E{m.group()}")
    return out


_MARKERS = re.compile(r"\s*[\[(]\s*(?:E\d+|\d+)(?:\s*[,;-]\s*(?:E\d+|\d+))*\s*[\])]")


# ---------------------------------------------------------------- fusion
def rrf(rankings, k=60, weights=None):
    """Reciprocal rank fusion over (channel, keys) rankings, each ranked best-first.

    A key scores weight[channel] / (k + rank), with its rank counted inside that ranking only.
    """
    scores = {}
    for channel, keys in rankings:
        w = (weights or {}).get(channel, 1.0)
        for rank, key in enumerate(dict.fromkeys(keys), 1):
            scores[key] = scores.get(key, 0.0) + w / (k + rank)
    return scores


def candidate_pool(docs, n_rounds, first, per_round):
    """Articles the selector reads: the first round's top `first`, then each later round's top `per_round`.

    Fused scores are only comparable within a round: the initial round sums several queries, an acquisition
    round usually one, so a single global ranking would bury the articles an action was run to find.
    """
    keys = []
    for r in map(str, range(n_rounds)):
        ranked = sorted((d for d in docs.values() if r in d["rounds"]), key=lambda d: (-d["rounds"][r], d["key"]))
        keys += [d["key"] for d in ranked[: first if r == "0" else per_round] if d["key"] not in keys]
    return [docs[k] for k in keys]


def priors(docs):
    """Each article's best fused score relative to the top score of the same round (1.0 = a round's best hit)."""
    top = {}
    for d in docs.values():
        for r, v in d["rounds"].items():
            top[r] = max(top.get(r, 0.0), v)
    return {key: max((v / top[r] for r, v in d["rounds"].items()), default=0.0) for key, d in docs.items()}


class Harness:
    def __init__(self, cfg):
        self.cfg = cfg
        paths = cfg["paths"]
        self.pubmed = index.pubmed(paths["pubmed_index"])
        pmc_path = Path(paths.get("pmc_index", ""))
        self.pmc = index.pmc(pmc_path) if cfg["retrieval"].get("use_pmc", True) and (pmc_path / "meta.json").exists() else None
        self.llm = LLM(**cfg["llm"])
        if cfg.get("dense"):
            from .dense import DenseIndex
            self.dense = DenseIndex(cfg["dense"])
        if cfg.get("rerank"):
            from .rerank import CrossEncoder
            self.encoder = CrossEncoder(cfg["rerank"])

    # ------------------------------------------------------------ stages
    def plan(self, s):
        t0 = time.time()
        out, usage = self.llm.chat([{"role": "system", "content": prompts.PLAN_SYSTEM},
                                    {"role": "user", "content": prompts.PLAN_USER.format(question=s.question)}],
                                   prompts.PLAN_SCHEMA, max_tokens=512)
        out = out or {}
        queries = [q for q in out.get("queries", []) if index.terms(q)][:5]
        facets = [f for f in out.get("facets", []) if f.strip()][:6]
        year = out.get("min_year")
        if not (isinstance(year, int) and 1900 < year <= 2030 and re.search(rf"\b{year}\b", s.question)):
            year = None  # only trust a year the question actually states
        s.plan = dict(queries=queries or [s.question], facets=facets, min_year=year)
        s.log("plan", t0, usage, plan=s.plan)

    def _doc(self, h):
        return dict(key=h["pmid"], pmid=h["pmid"], pmcid=h.get("pmcid"), doi=h.get("doi"), title=h.get("title", ""),
                    abstract=h.get("abstract", ""), year=h.get("year"), journal=h.get("journal", ""),
                    authors=h.get("authors", []), pub_types=h.get("pub_types", []), rrf=0.0, rounds={}, passages={})

    @staticmethod
    def _stub(key, pmcid):
        """A whitelisted full text whose PMID is not in the PubMed snapshot."""
        return dict(key=key, pmid=None, pmcid=pmcid, doi=None, title="", abstract="", year=None, journal="",
                    authors=[], pub_types=[], rrf=0.0, rounds={}, passages={})

    def _eligible(self, doc, min_year):
        if self.cfg["retrieval"].get("exclude_retracted", True) and "Retracted Publication" in doc["pub_types"]:
            return False
        return not (min_year and doc.get("year") and doc["year"] < min_year)

    def _admit(self, s, doc, min_year):
        """True if the article is in the state, adding it first when it is new and eligible."""
        if doc["key"] not in s.docs:
            if not self._eligible(doc, min_year):
                return False
            s.docs[doc["key"]] = doc
        return True

    def _rank_articles(self, s, scores, queries, rid):
        """Fuse the bounded neural ranking with the full BM25 fusion list for this round."""
        cfg = self.cfg["rerank"]
        lexical = sorted(scores, key=lambda k: (-scores[k], k))
        shortlist = lexical[:cfg["depth"]]
        query = s.question if rid == "0" or len(queries) > 1 else " ".join([s.question, *queries])
        terms = set(stems(query))

        def passage(doc):
            texts = (p["text"] for p in doc["passages"].values())
            return max(texts, key=lambda t: len(terms.intersection(stems(t))), default="")

        texts = []
        for key in shortlist:
            d = s.docs[key]
            texts.append(" ".join([d["title"], d["abstract"], passage(d)]).strip())
        logits = self.encoder.score(query, texts)
        neural = [key for key, _ in sorted(zip(shortlist, logits, strict=True), key=lambda p: -p[1])]
        merged = rrf([("lexical", lexical), ("neural", neural)], k=cfg["rank_constant"],
                     weights={"neural": cfg["weight"]})
        return merged, dict(keys=shortlist, logits=logits)

    def retrieve(self, s, queries, tag, rrf_k=60):
        """One retrieval round: BM25 per query over the article index and the full-text passage index.

        Each (query, index) ranking is fused on its own ranks, so the best full-text hit counts as much as the
        best abstract hit. The fused score is stored per round (doc["rounds"]); `candidate_pool` gives each
        round its own quota.
        """
        t0, cfg, min_year = time.time(), self.cfg["retrieval"], s.plan.get("min_year")
        extra = tag == "SEARCH_EXPANDED"
        if extra:
            cfg = {**cfg, **self.cfg["expansion"]}
        must = [index.year_range(self.pubmed, min_year)] if min_year else []
        rid, before, rankings = str(len(s.rounds)), len(s.docs), []
        for q in queries:
            rankings.append(("pubmed", [h["pmid"] for h in self.pubmed.search(q, cfg["k_per_query"], must)
                                        if self._admit(s, self._doc(h), min_year)]))
            if self.pmc:
                hits = []
                for p in self.pmc.search(q, cfg["pmc_passages_per_query"]):
                    key = p.get("pmid") or p["pmcid"]
                    if key not in s.docs:
                        h = self.pubmed.get("pmid", key) if p.get("pmid") else None
                        if not self._admit(s, self._doc(h) if h else self._stub(key, p["pmcid"]), min_year):
                            continue
                    s.docs[key]["passages"][p["pid"]] = dict(section=p.get("section", ""), kind=p.get("kind"),
                                                             text=p["text"])
                    hits.append(key)
                rankings.append(("pmc", hits))
        channels = dict(cfg.get("channel_weights", {}))
        dense_hits = []
        dcfg = self.cfg.get("dense", {})
        if dcfg and (extra or (rid == "0" and dcfg.get("initial"))):
            limit = dcfg["k"]
            depth = limit * dcfg.get("year_overfetch", 1) if min_year else limit
            for pmid in self.dense.search(s.question, depth):
                # Resolve against the current snapshot even for an externally built matrix.
                hit = self.pubmed.get("pmid", pmid)
                if hit and self._admit(s, self._doc(hit), min_year):
                    dense_hits.append(pmid)
                    if len(dense_hits) == limit:
                        break
            rankings.append(("dense", dense_hits))
            channels["dense"] = dcfg["weight"]
        raw = rrf(rankings, rrf_k, channels)
        scores, ranking = raw, {}
        if self.cfg.get("rerank") and raw:
            tr = time.time()
            scores, ranking = self._rank_articles(s, raw, queries, rid)
            ranking["seconds"] = round(time.time() - tr, 3)
        for key, v in scores.items():
            s.docs[key]["rounds"][rid] = v
            s.docs[key]["rrf"] += raw[key]
        s.rounds.append(dict(tag=tag, queries=list(queries)))
        top = sorted(scores, key=lambda key: (-scores[key], key))[:30]
        s.log("retrieve", t0, tag=tag, round=int(rid), queries=list(queries), new_docs=len(s.docs) - before,
              total_docs=len(s.docs), dense_hits=dense_hits, rerank=ranking, top=[(key, round(scores[key], 4)) for key in top])

    def spans_of(self, doc):
        key, out = doc["key"], []
        if doc.get("title"):
            out.append(dict(id=f"{key}#t", key=key, view="title", section="Title", text=doc["title"]))
        for i, sent in enumerate(sentences(doc.get("abstract") or "")):
            out.append(dict(id=f"{key}#a{i}", key=key, view="abstract", section="Abstract", text=sent))
        for pid, p in doc.get("passages", {}).items():
            for j, sent in enumerate(sentences(p["text"])):
                out.append(dict(id=f"{pid}.s{j}", key=key, view="fulltext", section=p["section"], text=sent))
        return out

    def select(self, s):
        """Score candidate sentences against the information need; keep the best few per article."""
        t0, cfg, rcfg = time.time(), self.cfg["select"], self.cfg["retrieval"]
        docs = candidate_pool(s.docs, len(s.rounds), rcfg["docs"], rcfg.get("docs_per_round", 8))
        if cfg.get("complementary"):
            from .selection import complementary_order
            docs = complementary_order(docs, s)
        trials = set()
        if cfg.get("read_trials"):
            from .selection import trial_order
            docs, trials = trial_order(docs, s.question)
        prior = priors(s.docs)
        cands = [sp for d in docs for sp in self.spans_of(d) if len(sp["text"]) >= 30]
        weights = {}
        for text, w in ([(f, 1.0) for f in s.plan["facets"]] + [(q, 1.0) for q in s.plan["queries"]] + [(s.question, 2.0)]):
            for t in stems(text):
                weights[t] = max(weights.get(t, 0), w)
        toks = {sp["id"]: set(stems(sp["text"])) for sp in cands}
        df = Counter(t for ts in toks.values() for t in ts)
        n, avg = len(cands) or 1, (sum(len(t) for t in toks.values()) / len(cands)) if cands else 1

        def score(sp):
            ts = toks[sp["id"]]
            lex = sum(weights[t] * math.log(1 + n / df[t]) for t in ts if t in weights)
            return lex / (0.5 + 0.5 * len(ts) / avg) * (1 + cfg.get("doc_prior", 0.5) * prior[sp["key"]])

        def cap(key):  # an article read in full by an action may contribute more sentences
            return cfg["max_per_doc"] + (cfg.get("read_extra", 3) if s.docs[key].get("read") else 0)

        neural = {}
        if cfg.get("context_docs"):
            from .selection import context_spans
            ranked = context_spans(docs, cands, score, cfg, trials)
        elif cfg.get("sentence_depth"):
            from .selection import rank_spans
            ranked, neural = rank_spans(self.encoder, s, docs, cands, score, cfg)
        else:
            ranked = sorted(cands, key=score, reverse=True)
        per_doc, chosen = Counter(), []
        for sp in ranked:
            if per_doc[sp["key"]] < cap(sp["key"]) and (cfg.get("context_docs") or neural or score(sp) > 0):
                per_doc[sp["key"]] += 1
                chosen.append(sp)
            if len(chosen) >= cfg["spans"]:
                break
        order = {d["key"]: i for i, d in enumerate(docs)}
        if neural or cfg.get("context_docs"):
            source_order = {sp["id"]: i for i, sp in enumerate(cands)}
            chosen.sort(key=lambda sp: source_order[sp["id"]])
        else:
            chosen.sort(key=lambda sp: (order[sp["key"]], sp["id"]))
        for sp in chosen:
            s.spans[sp["id"]] = sp
        s.evidence = [sp["id"] for sp in chosen]
        s.log("select", t0, candidates=len(cands), pool=[d["key"] for d in docs], spans=s.evidence,
              sentence_logits=neural, trials=sorted(trials))

    def evidence_block(self, s):
        lines, emap, last = [], {}, None
        for i, sid in enumerate(s.evidence, 1):
            sp = s.spans[sid]
            if sp["key"] != last:
                d, last = s.docs[sp["key"]], sp["key"]
                au = (d["authors"][0] + " et al.") if d.get("authors") else "Anon."
                kinds = ", ".join(t for t in d.get("pub_types", []) if t != "Journal Article")[:60]
                lines.append(f"Article: {au} {d.get('year') or ''}. {d.get('journal', '')}. \"{d.get('title', '')}\""
                             + (f" [{kinds}]" if kinds else ""))
            where = f" ({sp['section']})" if sp["view"] == "fulltext" and sp["section"] else ""
            lines.append(f"  [E{i}]{where} {sp['text']}")
            emap[f"E{i}"] = sid
        return "\n".join(lines), emap

    def compose(self, s, *, early_memory=None):
        t0, cfg = time.time(), self.cfg["compose"]
        if not s.evidence:
            s.answer = []
            s.log("compose", t0, sentences=0, note="no evidence")
            return
        block, emap = self.evidence_block(s)
        if self.cfg.get("reader"):
            from .reader import read
            try:
                findings, usage = read(self.llm, s.question, block, emap, s.spans, self.cfg["reader"])
                error = None
            except RuntimeError as exc:
                findings, usage, error = [], None, str(exc)
            s.log("read", t0, usage, findings=findings, emap=emap, fallback=not findings, error=error)
            t0 = time.time()
            if findings:
                hints = "\n".join(f'[{f["evidence"]}] {f["claim"]}' for f in findings)
                block += ("\n\nReader highlights (partial quotes, possibly incomplete). Verify against "
                          "the full numbered sentences above, including their qualifiers.\n" + hints)
        user = prompts.COMPOSE_USER.format(question=s.question, facets="; ".join(s.plan["facets"]) or "n/a",
                                           evidence=block, min_sentences=cfg["min_sentences"],
                                           max_sentences=cfg["max_sentences"])
        schema = copy.deepcopy(prompts.COMPOSE_SCHEMA)  # decoding enforces the sentence-count range
        schema["properties"]["sentences"].update(minItems=cfg["min_sentences"], maxItems=cfg["max_sentences"])
        system = prompts.COMPOSE_SYSTEM
        if cfg.get("precise"):
            system += prompts.PRECISE
            evidence = schema["properties"]["sentences"]["items"]["properties"]["evidence"]
            evidence.update(minItems=1, items={"type": "string", "enum": list(emap)})
        if cfg.get("focused"):
            system += prompts.FOCUSED
        if cfg.get("check_intervals"):
            system += prompts.INTERVALS
        if any(e.get("trials") for e in s.events if e["stage"] == "select"):
            system += prompts.TRIALS
        if any(e.get("trial_blocks") for e in s.events):
            system += prompts.REGISTERED_TRIALS
        suffix = ""
        if early_memory is None:
            early_memory = len(s.rounds) > 1
        if self.cfg.get("claim_verification") and early_memory:
            from .result_memory import hints
            suffix = hints(self, s)
            user += suffix
            t0 = time.time()
        if self.cfg.get("question_graph"):
            from . import question_graph
            instructions, links = question_graph.initial(self, s, emap)
            system += instructions
            user += links
            t0 = time.time()
        if self.cfg.get("report_identity"):
            from .report_identity import GUIDE
            system += GUIDE
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        out, usage = self.llm.chat(msgs, schema, max_tokens=cfg.get("max_tokens", 1500))
        if out is None:  # truncated/degenerate JSON: one sampled retry escapes greedy repetition loops
            out, retry = self.llm.chat(msgs, schema, max_tokens=cfg.get("max_tokens", 1500), temperature=0.7)
            usage = dict(retry, prompt=usage["prompt"] + retry["prompt"], completion=usage["completion"] + retry["completion"],
                         seconds=round(usage["seconds"] + retry["seconds"], 3), retried=True)
        answer, dropped = [], 0
        for item in (out or {}).get("sentences", []):
            text = _MARKERS.sub("", item.get("text", "")).strip()
            ids = [emap[e] for e in _evidence_ids(item.get("evidence", [])) if e in emap]
            if text and ids and text not in {a["text"] for a in answer}:
                answer.append(dict(text=text, spans=ids))
            else:
                dropped += 1
        kept = not answer and bool(s.answer)  # never replace a valid answer with an empty one
        if not kept:
            s.answer = answer[: cfg["max_sentences"]]
        s.log("compose", t0, usage, sentences=len(s.answer), dropped=dropped, kept_previous=kept, answer=s.answer)
        return bool(suffix)

    def verify(self, s):
        t0 = time.time()
        if self.cfg["compose"].get("check_intervals") and s.answer:
            from .intervals import check
            checked, alerts = [], []
            for i, a in enumerate(s.answer, 1):
                text, issues = check(a["text"], [s.spans[sid]["text"] for sid in a["spans"]],
                                     omit_unverified=True)
                checked.append(dict(a, text=text))
                alerts.extend(dict(issue, sentence=i) for issue in issues)
            s.answer = checked
            s.log("intervals", t0, alerts=alerts)
            t0 = time.time()
        if self.cfg["compose"].get("verify", "none") != "llm" or not s.answer:
            return
        kept, usages = [], []
        for a in s.answer:
            ev = "\n".join(f"- {s.spans[i]['text']}" for i in a["spans"])
            out, usage = self.llm.chat([{"role": "system", "content": prompts.VERIFY_SYSTEM},
                                        {"role": "user", "content": prompts.VERIFY_USER.format(claim=a["text"], evidence=ev)}],
                                       prompts.VERIFY_SCHEMA, max_tokens=20)
            usages.append(usage)
            if out is None or out.get("supported", True):
                kept.append(a)
        removed = len(s.answer) - len(kept)
        s.answer = kept or s.answer  # never return an empty answer because the verifier rejected everything
        total = {k: sum(u[k] for u in usages) for k in ("prompt", "completion", "seconds")}
        s.log("verify", t0, dict(model=self.llm.model, **total), removed=removed)

    def acquire(self, s, leads=None):
        """One complementary retrieval action after a verified exportable draft."""
        from . import expansion

        cfg = self.cfg["expansion"]
        if leads is None:
            t0 = time.time()
            leads, usage = expansion.expand(self.llm, s.question, s.plan["queries"], cfg)
            s.log("expand", t0, usage, leads=leads)
        if not leads and not self.cfg.get("dense"):
            return False
        s.log("action", time.time(), action=dict(kind="SEARCH_EXPANDED", target="complementary evidence"))
        self.retrieve(s, [item["query"] for item in leads], "SEARCH_EXPANDED", rrf_k=20)
        t0 = time.time()
        studies = None
        if cfg.get("choose_studies"):
            from .study import choose
            studies, usage = choose(self.llm, s, cfg)
            s.log("choose_studies", t0, usage, studies=studies)
            t0 = time.time()
            if not studies:
                return False
        selected = expansion.update_window(self, s, cfg, studies)
        s.log("select", t0, **selected)
        return bool(selected["acquired"] or selected["revisited"])

    def update(self, s, incremental=True):
        if incremental and s.answer:
            from .revision import revise

            t0 = time.time()
            block, emap = self.evidence_block(s)
            answer, usage, changes = revise(self.llm, s, block, emap, self.cfg["revision"])
            if self.cfg["revision"].get("audit"):
                s.log("propose_edits", t0, usage, proposals=changes)
                self.check_edits(s, changes)
            else:
                s.answer = answer
                s.log("compose", t0, usage, sentences=len(answer), changes=changes, answer=answer)
        else:
            self.compose(s)
        self.verify(s)

    def check_edits(self, s, proposals):
        from .edit_audit import audit
        t0 = time.time()
        answer, usage, decisions = audit(self.llm, s, proposals, self.cfg["revision"])
        accepted = {d["index"] for d in decisions if d["accepted"]}
        changes = []
        for i, item in enumerate(proposals):
            if i in accepted or item["op"] == "keep":
                changes.append(item)
            elif item["sentence"]:
                old = s.answer[item["sentence"] - 1]
                changes.append(dict(op="keep", sentence=item["sentence"], support="unverified", **old))
        s.answer = answer
        s.log("compose", t0, usage, sentences=len(answer), changes=changes, decisions=decisions, answer=answer)

    # ------------------------------------------------------------ loop
    def _draft_arm(self):
        """The draft study intervenes only on the single-write, zero-round path."""
        arm = self.cfg.get("draft_ablation", "A")
        if arm not in ("A", "B", "C"):
            raise ValueError("Unknown draft ablation arm")
        if arm != "A" and (self.cfg["policy"].get("max_rounds", 0) or any(
                self.cfg.get(k, {}).get("early_recompositions", 0)
                for k in ("condition_graph", "question_graph"))):
            raise ValueError("Draft ablation requires one initial opportunity and no policy rounds")
        return arm

    def draft(self, qid, question, plan=None):
        """Checkpoint immediately before any optional acquisition actions."""
        s = State(qid, question)
        if plan is None:
            self.plan(s)
        else:
            s.plan = copy.deepcopy(plan)
            s.log("plan", time.time(), plan=s.plan, replay=True)
        self.retrieve(s, s.plan["queries"] + [question], tag="initial")
        self.select(s)
        if self._draft_arm() != "C":
            self.compose(s)
        return s

    def from_draft(self, s):
        arm = self._draft_arm()
        if arm != "A":
            if any(e["stage"] in ("claim_decision", "draft_ablation") for e in s.events):
                raise ValueError("Draft ablation requires a fresh checkpoint")
            drafts = [e for e in s.events if e["stage"] == "compose"]
            if len(drafts) != int(arm == "B") or (arm == "C" and s.answer):
                raise ValueError("Unexpected initial draft for arm " + arm)
            initial = list(s.evidence)
        choose = policy.POLICIES[self.cfg["policy"]["name"]]
        for _ in range(self.cfg["policy"].get("max_rounds", 0)):
            t0 = time.time()
            candidates = policy.propose(self, s)
            action = choose(self, s, candidates)
            s.log("policy", t0, candidates=candidates, chosen=action)
            if action["kind"] == "STOP":
                break
            policy.execute(self, s, action)
            self.select(s)
            self.compose(s)
        if arm != "C":
            self.verify(s)
        acquired = bool(self.cfg.get("expansion") and self.acquire(s))
        if arm != "A":
            # Expansion has consumed B's citations. Keep only their IDs for the deep
            # window. Clearing prose here also disables accidental kept_previous reuse.
            retained = list(dict.fromkeys(i for row in s.answer for i in row["spans"]))
            s.log("draft_ablation", time.time(), arm=arm, draft_sentences=len(s.answer),
                  retained=retained, acquired=acquired)
            s.answer = []
            if not acquired:
                s.evidence = initial
        return s, acquired

    def initial(self, qid, question, plan=None):
        return self.from_draft(self.draft(qid, question, plan))

    def run(self, qid, question, plan=None, *, shared_write=None, fast_backend=None):
        if self.cfg.get("fast", {}).get("enabled") is True:
            from .fast_core import run
            if shared_write is not None or plan is not None:
                raise ValueError("Fast v1 requires an original question without shared outputs or plans")
            return run(self, qid, question, backend=fast_backend)
        if fast_backend is not None:
            raise ValueError("fast_backend requires fast.enabled")
        binding = self.cfg.get("condition_graph")
        early = self.cfg.get("question_graph")
        if binding and early:
            raise ValueError("Choose one graph intervention")
        if binding or early:
            state = self.draft(qid, question, plan)
            for _ in range((binding or early).get("early_recompositions", 0)):
                self.compose(state, early_memory=False)
            state = self.finish_initial(*self.from_draft(state))
        else:
            state = self.finish_initial(*self.initial(qid, question, plan))
        if self.cfg.get("reconsider"):
            if self.cfg.get("evidence_policy") or not self.cfg.get("scope_synthesis"):
                raise ValueError("Reconsideration requires scope synthesis and no competing late policy")
            from . import reconsider
            reconsider.run(self, state)
        if binding:
            from . import condition_graph
            condition_graph.update(self, state, binding["view"])
        if early and early.get("audit"):
            from . import dependency_audit
            dependency_audit.audit(self, state)
        if self.cfg.get("evidence_policy"):
            from . import evidence_policy
            cap = self.cfg["evidence_policy"]["max_rounds"]
            for _ in evidence_policy.checkpoints(self, state, cap):
                pass
        if self.cfg.get("report_contract", {}).get("shadow") is True:
            from .report_contract import shadow
            shadow(state)
        if self.cfg.get('full_writer', {}).get('enabled') is True:
            from .full_writer import deliver
            deliver(self, state, shared_write=shared_write)
        return state

    def finish_initial(self, s, acquired):
        ablated = self.cfg.get("draft_ablation") in ("B", "C")
        if ablated:
            window = list(s.evidence)
        if acquired:
            if self.cfg.get("focus"):
                from . import focus
                focus.update(self, s)
            elif self.cfg.get("verifier"):
                from . import adaptive
                adaptive.update(self, s)
            else:
                self.update(s, incremental=bool(self.cfg.get("revision")))
        if ablated and not s.answer and (not acquired or s.events[-1].get("note") == "empty focus proposal"):
            # No early answer is available as a fallback. Give the generic writer
            # the last usable window once. finalize checks the new A candidates.
            s.evidence = window
            s.log("draft_fallback", time.time(), spans=list(window),
                  reason="empty focus proposal" if acquired else "no expansion evidence")
            self.compose(s)
            self.verify(s)
        return self.finalize(s)

    def finalize(self, s):
        # Acquisition may find no new evidence, or the focused rewrite can be empty.
        # The original draft must pass the same checks before export.
        if self.cfg.get("claim_verification") and s.answer and not any(
                e["stage"] == "claim_decision" for e in s.events):
            from . import adaptive
            adaptive.reconcile(self, s, [], preserve_order=True)
        if self.cfg.get("study_context", {}).get("enabled"):
            from .study_context import audit_focus
            audit_focus(self, s)
        if self.cfg.get("report_reader"):
            from .report_reader import update
            update(self, s)
        if self.cfg.get("study_binding"):
            from . import study_binding
            study_binding.update(self, s)
        if self.cfg.get("scope_synthesis"):
            from . import scope_synthesis
            scope_synthesis.update(self, s, self.cfg["scope_synthesis"]["view"])
        return s
