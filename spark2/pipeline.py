"""SPARK v2 pipeline: plan -> retrieve -> read (evidence cards) -> evidence map -> write -> verify -> export.

One model for every LLM stage. Evidence cards are atomic, condition-complete findings anchored to
verbatim sentence ids of their source paper, so citations and excerpts are derived mechanically.
"""
import asyncio
import json
import re
import time

from . import prompts as P
from .text import clip, numbers, unsupported_numbers

META = re.compile(r"\b(provided|available|retrieved|these|the) (studies|evidence|cards|excerpts|papers|sources)\b(?! (?:show|found|report|indicate|suggest))"
                  r"|\bno (?:conflicting|contradictory) (?:evidence|findings|results)\b|\bcards?\b|\bevidence base\b", re.I)


def _repair_evidence(claim, ev, ctx, units):
    """Re-bind evidence to the sentences that actually contain the claim's numbers.

    Returns (evidence, context, remaining_unfound_numbers, repaired_flag)."""
    flagged = unsupported_numbers(claim, " ".join(units[s]["text"] for s in ev + ctx))
    if not flagged:
        return ev, ctx, [], False
    remaining, chosen = set(flagged), []
    cand = [(uid, numbers(u["text"])) for uid, u in units.items()]
    while remaining and len(chosen) < 3:
        uid, nums = max(cand, key=lambda x: len(x[1] & remaining))
        gain = nums & remaining
        if not gain:
            break
        chosen.append(uid)
        remaining -= gain
    if not chosen:
        return ev, ctx, sorted(remaining), False
    order = list(units)
    new_ev = sorted(set(chosen), key=order.index)
    new_ctx = [x for x in dict.fromkeys(ev + ctx) if x not in new_ev][:3]
    return new_ev, new_ctx, sorted(remaining), True


_STOP = set("a an the and or of in on at to for with by from as is are was were be been than that this these those "
             "its their his her it which who whom whose while whereas both each also not no".split())


def _content_tokens(t):
    return {w for w in re.findall(r"[a-z0-9.%-]+", (t or "").lower()) if w not in _STOP}


def _deletion_only(original, revised):
    """True if the revision introduces no content word or number that the original lacks."""
    new = _content_tokens(revised) - _content_tokens(original)
    new = {w.strip(".,;:") for w in new} - {""} - _content_tokens(original)
    return not new


def _facet_list(plan):
    return "\n".join(f"{f['id']}: {f['need']}" for f in plan["facets"])


def _paper_text(pk):
    au = pk["authors"]
    first = (au[0].split()[0] if au else "")
    head = [f"PMID: {pk['pmid'] or '-'} | PMCID: {pk['pmcid'] or '-'} | Year: {pk['year'] or '-'} | Journal: {pk['journal']}",
            f"First author: {first or '-'} | Publication types: {', '.join(pk['pub_types'][:6]) or '-'}",
            f"Title: {pk['title']}"]
    lines, last = [], None
    for u in pk["units"]:
        if u["section"] != last:
            lines.append(f"[{u['section']}]")
            last = u["section"]
        lines.append(f"{u['id']}: {u['text']}")
    return "\n".join(head + lines)


def _study_line(c):
    s = c["study"]
    bits = [s.get("design", ""), str(c["year"] or ""), f"PMID {c['pmid']}" if c.get("pmid") else f"{c['pmcid']}"]
    return f"{s.get('label') or c['paper_key']} ({'; '.join(b for b in bits if b)})"


def _card_block(c, with_study=True):
    lines = [f"[{c['id']}] {_study_line(c)} — facets: {', '.join(c['facets']) or '-'}"]
    if with_study:
        s = c["study"]
        ctx = "; ".join(f"{k}: {clip(s.get(v, ''), 160)}" for k, v in
                        [("population", "population"), ("intervention", "intervention_or_exposure"),
                         ("comparator", "comparator"), ("follow-up", "follow_up")] if s.get(v))
        if ctx:
            lines.append(f"  study: {ctx}")
    lines.append(f"  claim: {c['claim']}")
    if c.get("effect"):
        lines.append(f"  effect: {c['effect']}")
    return "\n".join(lines)


class Pipeline:
    def __init__(self, llm, retriever, reranker, cfg=None):
        self.llm, self.ret, self.rr = llm, retriever, reranker
        self.cfg = dict(n_candidates=200, n_read=30, per_facet=3, per_entity=2, n_passages=6, max_units=60,
                        followup=True, n_read_followup=8, think_map=False, think_write=False,
                        verify=True, max_read_tokens=3000, rerank_threads=None)
        self.cfg.update(cfg or {})

    # ---------------------------------------------------------------- stages
    async def plan(self, qid, question):
        msgs = [{"role": "system", "content": P.PLAN_SYSTEM}, {"role": "user", "content": f"Question: {question}"}]
        plan = await self.llm.chat(msgs, schema=P.PLAN_SCHEMA, max_tokens=2048, tag="plan", qid=qid)
        for i, f in enumerate(plan["facets"], 1):
            f["id"] = f"f{i}"
        return plan

    def _named_study_candidates(self, plan, cands):
        """Extra candidates for named studies: content query in the stated year window + NCT backfill."""
        named = [e for e in plan.get("entity_expansions", []) if e.get("named_study")]
        have = {k for k, _, _ in cands}
        extra, nct_of = [], {}
        for e in named:
            q = (e.get("content_query") or e.get("expansion") or "").strip()
            yr = e.get("year")
            if q:
                for h in self.ret.pubmed_search(q, 25, (yr - 1) if yr else None, (yr + 1) if yr else None):
                    if h["pmid"] not in have:
                        have.add(h["pmid"]); extra.append((h["pmid"], 0.0, h))
            # NCT backfill: registry ids that co-occur with the study name in >=2 candidate abstracts
            name = e["entity"].lower()
            toks = [t for t in re.findall(r"[a-z0-9]+", name) if len(t) > 2]
            ncts = {}
            for _, _, d in cands + extra:
                txt = f"{d.get('title') or ''} {d.get('abstract') or ''}"
                low = txt.lower()
                if toks and all(t in low for t in toks):
                    for n in set(re.findall(r"NCT\d{8}", txt)):
                        ncts[n] = ncts.get(n, 0) + 1
            best = [n for n, c in sorted(ncts.items(), key=lambda x: -x[1]) if c >= 2][:2]
            nct_of[e["entity"]] = best
            for n in best:
                for h in self.ret.pubmed_search(n, 15):
                    if h["pmid"] not in have and n in (h.get("abstract") or ""):
                        have.add(h["pmid"]); extra.append((h["pmid"], 0.0, h))
        return extra, nct_of

    def _retrieve_sync(self, question, plan, exclude=(), queries=None, focus=None, n_read=None):
        queries = list(dict.fromkeys((queries or (plan["queries"] + [question]))))
        cands = self.ret.multi_search(queries, year_lo=plan.get("year_min"), year_hi=plan.get("year_max"))
        cands = [c for c in cands if c[0] not in exclude][: self.cfg["n_candidates"]]
        nct_of = {}
        if queries is None or not focus:  # first round: add named-study candidates
            extra, nct_of = self._named_study_candidates(plan, cands)
            cands += [c for c in extra if c[0] not in exclude]
        if not cands:
            return [], []
        texts = [f"{d.get('title') or ''} {d.get('abstract') or ''}" for _, _, d in cands]
        focus = focus or [f["need"] for f in plan["facets"]]
        exp = " ".join(e["expansion"] for e in plan.get("entity_expansions", []))[:300]
        q_scores = self.rr.score(question + (" " + exp if exp else ""), texts)
        f_scores = [self.rr.score(f, texts) for f in focus]
        n_read = n_read or self.cfg["n_read"]
        chosen = []
        # reserved slots: likely primary reports of each named study
        for e in plan.get("entity_expansions", []) if not exclude else []:
            if not e.get("named_study"):
                continue
            es = self.rr.score(f"{e['entity']}: {e['expansion']}", texts)
            ncts = nct_of.get(e["entity"], [])
            def bonus(i):
                d = cands[i][2]
                pt = " ".join(d.get("pub_types") or [])
                b = 2.0 if ("Randomized Controlled Trial" in pt or "Clinical Trial" in pt) else 0.0
                if e.get("year") and d.get("year") and abs(d["year"] - e["year"]) <= 1:
                    b += 1.5
                if any(n in (d.get("abstract") or "") for n in ncts):
                    b += 3.0
                if "Review" in pt or "Meta-Analysis" in pt:
                    b -= 1.0
                return b
            for i in sorted(range(len(cands)), key=lambda i: -(es[i] + bonus(i)))[: self.cfg["per_entity"]]:
                if i not in chosen:
                    chosen.append(i)
        for fs in f_scores:  # per-facet coverage
            for i in sorted(range(len(cands)), key=lambda i: -(fs[i] + 0.5 * q_scores[i]))[: self.cfg["per_facet"]]:
                if i not in chosen:
                    chosen.append(i)
        for i in sorted(range(len(cands)), key=lambda i: -q_scores[i]):
            if len(chosen) >= n_read:
                break
            if i not in chosen:
                chosen.append(i)
        ranked = [dict(key=cands[i][0], rrf=round(cands[i][1], 5), ce=round(q_scores[i], 3),
                       ce_facets=[round(fs[i], 3) for fs in f_scores], title=clip(cands[i][2].get("title"), 140),
                       year=cands[i][2].get("year"), chosen=(i in chosen)) for i in range(len(cands))]
        focus_q = question + " " + " ".join(focus)
        packets = []
        for i in chosen:
            pk = self.ret.packet(cands[i][2], focus_q, n_passages=self.cfg["n_passages"], max_units=self.cfg["max_units"])
            if pk["units"]:
                pk["rank"] = len(packets) + 1
                packets.append(pk)
        return ranked, packets

    async def read(self, qid, question, plan, pk, idx):
        msgs = [{"role": "system", "content": P.READ_SYSTEM},
                {"role": "user", "content": f"Question: {question}\n\nFacets:\n{_facet_list(plan)}\n\nPaper:\n{_paper_text(pk)}"}]
        try:
            out = await self.llm.chat(msgs, schema=P.READ_SCHEMA, max_tokens=self.cfg["max_read_tokens"], tag="read", qid=qid)
        except Exception as e:  # one unreadable paper must not sink the question
            return dict(paper=pk["key"], error=str(e)[:200]), []
        units = {u["id"]: u for u in pk["units"]}
        cards = []
        facet_ids = {f["id"] for f in plan["facets"]}
        for j, f in enumerate(out.get("findings", []), 1):
            ev = [s for s in f.get("evidence", []) if s in units]
            ctx = [s for s in f.get("context", []) if s in units and s not in ev]
            if not ev or not f.get("claim"):
                continue
            ev, ctx, unfound, repaired = _repair_evidence(f["claim"] + " " + f.get("effect", ""), ev, ctx, units)
            cards.append(dict(id=f"P{idx}.F{j}", paper_key=pk["key"], pmid=pk["pmid"], pmcid=pk["pmcid"], year=pk["year"],
                              title=pk["title"], study=out["study"], facets=[x for x in f.get("facets", []) if x in facet_ids],
                              claim=f["claim"].strip(), outcome=f.get("outcome", ""), effect=f.get("effect", ""),
                              direction=f.get("direction", ""), evidence=ev, context=ctx, num_flags=unfound,
                              repaired=repaired))
        return out, cards

    async def evidence_map(self, qid, question, plan, cards):
        body = "\n\n".join(_card_block(c, with_study=False) for c in cards)
        msgs = [{"role": "system", "content": P.MAP_SYSTEM},
                {"role": "user", "content": f"Question: {question}\n\nFacets:\n{_facet_list(plan)}\n\nEvidence cards:\n{body}"}]
        return await self.llm.chat(msgs, schema=P.MAP_SCHEMA, max_tokens=6000 if self.cfg["think_map"] else 3000,
                                   think=self.cfg["think_map"], tag="map", qid=qid)

    async def write(self, qid, question, plan, emap, cards):
        used = []
        for kp in emap["key_points"]:
            used += kp["cards"]
        for cf in emap["conflicts"]:
            used += cf["cards"]
        ids = {c["id"] for c in cards}
        keep = [c for c in cards if c["id"] in set(used)] or cards
        plan_txt = "\n".join(f"{i}. ({kp['kind']}) {kp['point']}  [cards: {', '.join(x for x in kp['cards'] if x in ids)}]"
                             for i, kp in enumerate(emap["key_points"], 1))
        conf_txt = "\n".join(f"- {c['description']} (reasons: {c['reasons']}) [cards: {', '.join(c['cards'])}]"
                             for c in emap["conflicts"]) or "- none identified"
        body = "\n\n".join(_card_block(c) for c in keep)
        msgs = [{"role": "system", "content": P.WRITE_SYSTEM},
                {"role": "user", "content": f"Question: {question}\n\nFacets:\n{_facet_list(plan)}\n\nAnswer plan:\n{plan_txt}\n\n"
                                            f"Conflicts / uncertainty:\n{conf_txt}\n\nEvidence cards:\n{body}"}]
        out = await self.llm.chat(msgs, schema=P.WRITE_SCHEMA, max_tokens=6000 if self.cfg["think_write"] else 2500,
                                  think=self.cfg["think_write"], tag="write", qid=qid)
        sents = []
        for s in out["sentences"]:
            cs = [c for c in dict.fromkeys(s.get("cards", [])) if c in ids]
            text = re.sub(r"\s*\[(?:P\d+\.F\d+[,;\s]*)+\]", "", s.get("text", "")).strip()
            if text and cs and not META.search(text):
                sents.append(dict(text=text, cards=cs))
        return sents

    def _excerpt_block(self, card, packets_by_key):
        pk = packets_by_key[card["paper_key"]]
        units = {u["id"]: u for u in pk["units"]}
        sids = card["evidence"] + card["context"]
        au = (pk.get("authors") or [""])[0].split(" ")[0]
        ident = f"Paper: {pk.get('title') or ''} ({au} {pk.get('year') or ''}; {card['study'].get('design', '')}; " \
                f"{'PMID ' + str(pk['pmid']) if pk.get('pmid') else pk.get('pmcid')})"
        return f"{ident}\n" + "\n".join(f"- {units[s]['text']}" for s in sids if s in units)

    async def verify(self, qid, question, sent, cards_by_id, packets_by_key):
        ex = "\n\n".join(self._excerpt_block(cards_by_id[c], packets_by_key) for c in sent["cards"])
        msgs = [{"role": "system", "content": P.VERIFY_SYSTEM},
                {"role": "user", "content": f"Question (context only): {question}\n\nSentence: {sent['text']}\n\nCited excerpts:\n{ex}"}]
        try:
            return await self.llm.chat(msgs, schema=P.VERIFY_SCHEMA, max_tokens=2048, tag="verify", qid=qid)
        except Exception as e:
            return dict(verdict="error", problems=str(e)[:200], revised="")

    # ---------------------------------------------------------------- orchestration
    async def run(self, qid, question):
        t0 = time.time()
        tr = dict(qid=qid, question=question, cfg=self.cfg, timings={})

        def mark(name, since):
            tr["timings"][name] = round(time.time() - since, 2)

        t = time.time(); plan = await self.plan(qid, question); mark("plan", t); tr["plan"] = plan
        t = time.time()
        ranked, packets = await asyncio.to_thread(self._retrieve_sync, question, plan)
        mark("retrieve", t); tr["candidates"] = ranked
        t = time.time()
        reads = await asyncio.gather(*[self.read(qid, question, plan, pk, i) for i, pk in enumerate(packets, 1)])
        mark("read", t)
        all_cards = [c for _, cs in reads for c in cs]
        cards = [c for c in all_cards if not c["num_flags"]]
        tr["cards_rejected"] = [c for c in all_cards if c["num_flags"]]
        tr["reads"] = [dict(key=pk["key"], rank=pk["rank"], fulltext=pk["fulltext"], n_units=len(pk["units"]), out=r)
                       for pk, (r, _) in zip(packets, reads)]
        if not cards:  # nothing usable was read: one broader retry with the plan's queries before giving up
            tr["no_cards_round1"] = True
        t = time.time()
        emap = await self.evidence_map(qid, question, plan, cards) if cards else dict(
            notes="no cards", facet_status=[], key_points=[], conflicts=[], missing=[f["need"] for f in plan["facets"]],
            followup_queries=plan["queries"][:4])
        mark("map", t)
        tr["map_round1"] = emap
        if self.cfg["followup"] and emap.get("followup_queries") and emap.get("missing"):
            t = time.time()
            seen = {pk["key"] for pk in packets}
            ranked2, packets2 = await asyncio.to_thread(
                self._retrieve_sync, question, plan, seen, emap["followup_queries"], emap["missing"],
                self.cfg["n_read_followup"])
            base = len(packets)
            reads2 = await asyncio.gather(*[self.read(qid, question, plan, pk, base + i) for i, pk in enumerate(packets2, 1)])
            new_cards = [c for _, cs in reads2 for c in cs if not c["num_flags"]]
            tr["cards_rejected"] += [c for _, cs in reads2 for c in cs if c["num_flags"]]
            tr["followup"] = dict(queries=emap["followup_queries"], missing=emap["missing"],
                                  reads=[dict(key=pk["key"], fulltext=pk["fulltext"], out=r) for pk, (r, _) in zip(packets2, reads2)])
            packets += packets2
            mark("followup_read", t)
            if new_cards:
                cards += new_cards
                t = time.time(); emap = await self.evidence_map(qid, question, plan, cards); mark("map2", t)
        tr["cards"] = cards
        valid = {c["id"] for c in cards}
        for kp in emap.get("key_points", []):
            kp["cards"] = [c for c in kp["cards"] if c in valid]
        emap["key_points"] = [kp for kp in emap.get("key_points", []) if kp["cards"]]
        for cf in emap.get("conflicts", []):
            cf["cards"] = [c for c in cf["cards"] if c in valid]
        tr["map"] = emap
        t = time.time()
        draft = await self.write(qid, question, plan, emap, cards) if cards else []
        mark("write", t)
        tr["draft"] = draft
        cards_by_id = {c["id"]: c for c in cards}
        packets_by_key = {pk["key"]: pk for pk in packets}
        final = draft
        if self.cfg["verify"] and draft:
            t = time.time()
            verdicts = await asyncio.gather(*[self.verify(qid, question, s, cards_by_id, packets_by_key) for s in draft])
            mark("verify", t)
            tr["verify"] = verdicts
            final = []
            for s, v in zip(draft, verdicts):
                rev = (v.get("revised") or "").strip()
                ev_text = " ".join(self._excerpt_block(cards_by_id[c], packets_by_key) for c in s["cards"])
                nums_ok = not unsupported_numbers(s["text"], ev_text)
                if v.get("verdict") in ("supported", "error"):
                    s["verify_action"] = "keep"
                    final.append(s)
                elif rev and not META.search(rev) and _deletion_only(s["text"], rev):
                    final.append(dict(text=rev, cards=s["cards"], revised_from=s["text"], verify_action="revise"))
                elif nums_ok and v.get("verdict") == "partially_supported":
                    s["verify_action"] = "keep_unrevisable"  # objection without a safe deletion: numbers check out
                    final.append(s)
                else:
                    others = {c for x in draft if x is not s for c in x["cards"]}
                    alt = [c for c in s["cards"] if c not in others and not cards_by_id[c]["num_flags"]]
                    if alt:  # fall back to the card's own validated claim instead of losing the result
                        final.append(dict(text=cards_by_id[alt[0]]["claim"], cards=[alt[0]], revised_from=s["text"],
                                          verify_action="card_fallback"))
                    else:
                        s["verify_action"] = "drop"
        tr["final"] = final
        tr["packets"] = [dict(key=pk["key"], pmid=pk["pmid"], pmcid=pk["pmcid"], title=pk["title"], year=pk["year"],
                              journal=pk["journal"], authors=pk["authors"][:4], fulltext=pk["fulltext"], units=pk["units"])
                         for pk in packets]
        tr["timings"]["total"] = round(time.time() - t0, 2)
        return tr


# -------------------------------------------------------------------- export
def to_submission(tr, team_id="medharness", submission_id="v2"):
    packets = {pk["key"]: pk for pk in tr["packets"]}
    cards = {c["id"]: c for c in tr["cards"]}
    refnum, used_units = {}, {}
    entries, body = [], []
    for i, s in enumerate(tr["final"], 1):
        nums = []
        for cid in s["cards"]:
            c = cards[cid]
            key = c["paper_key"]
            n = refnum.setdefault(key, str(len(refnum) + 1))
            used_units.setdefault(key, set()).update(c["evidence"] + c["context"])
            if n not in nums:
                nums.append(n)
        entries.append({f"sentence{i}": {"text": s["text"], "supported_citations": nums}})
        marker = f"[{', '.join(nums)}]"
        t = s["text"]
        body.append(f"{t[:-1]} {marker}." if t.endswith(".") else f"{t} {marker}")
    refs, lines = [], []
    for key, n in refnum.items():
        pk = packets[key]
        order = [u for u in pk["units"] if u["id"] in used_units[key]]
        pieces = ([pk["title"].strip()] if pk.get("title") else []) + [u["text"] for u in order]
        rid = ", ".join(x for x in [f"PMID: {pk['pmid']}" if pk.get("pmid") else "",
                                     f"PMCID: {pk['pmcid']}" if pk.get("pmcid") else ""] if x)
        refs.append(dict(reference_id=n, ref_excerpt=" ... ".join(pieces), record_id=rid))
        au = pk.get("authors") or []
        cit = ". ".join(x for x in [", ".join(au[:3]) + (", et al" if len(au) > 3 else ""), (pk.get("title") or "").rstrip("."),
                                     pk.get("journal") or "", str(pk.get("year") or "")] if x)
        lines.append(f"[{n}] {cit}. {rid}.")
    response = " ".join(body) + ("\nReferences\n" + "\n".join(lines) if lines else "")
    return dict(metadata=dict(team_id=team_id, submission_id=submission_id, info_need_id=tr["qid"], info_need=tr["question"]),
                response_str=response, sentences=entries, references=refs)
