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

META = re.compile(r"\b(?:provided|available|retrieved|supplied|given) (?:studies|evidence|cards|excerpts|papers|sources|data)\b"
                  r"|\b(?:the|these|cited) (?:cards|excerpts)\b|\bcards?\b|\bexcerpts?\b"
                  r"|\bno (?:conflicting|contradictory) (?:evidence|findings|results) (?:was|were) (?:identified|found)\b", re.I)
CARD_MARK = re.compile(r"\s*[\[(](?:cards?\s*:?\s*)?(?:P\d+\.F\d+[,;\s]*)+[\])]", re.I)


def _repair_evidence(claim, ev, ctx, units):
    """Add the sentences that contain the claim's numbers when the cited ones lack them.

    Keeps the reader's own evidence (it usually holds the result) and appends covering sentences.
    Returns (evidence, context, remaining_unfound_numbers, repaired_flag)."""
    flagged = unsupported_numbers(claim, " ".join(units[s]["text"] for s in ev + ctx))
    if not flagged:
        return ev, ctx, [], False
    remaining, chosen = set(flagged), []
    cand = [(uid, numbers(u["text"])) for uid, u in units.items() if uid not in ev and uid not in ctx]
    while remaining and len(chosen) < 3 and cand:
        uid, nums = max(cand, key=lambda x: len(x[1] & remaining))
        gain = nums & remaining
        if not gain:
            break
        chosen.append(uid)
        remaining -= gain
    if not chosen:
        return ev, ctx, sorted(remaining), False
    order = list(units)
    new_ev = sorted(set(ev) | set(chosen), key=order.index)[:4]
    new_ctx = [x for x in ctx if x not in new_ev][:3]
    return new_ev, new_ctx, sorted(remaining), True


def _hard_reject(unfound):
    """Discard a card only for numbers that look like results; one small integer (duration/count) is tolerated."""
    if not unfound:
        return False
    if len(unfound) == 1:
        try:
            v = float(unfound[0])
            return not (v.is_integer() and v <= 31)
        except ValueError:
            return True
    return True


_STOP = set("a an the and or of in on at to for with by from as is are was were be been than that this these those "
             "its their his her it which who whom whose while whereas both each also not no".split())


def _content_tokens(t):
    return {w.strip(".,;:()[]") for w in re.findall(r"[a-z0-9][a-z0-9.%\-]*", (t or "").lower())} - _STOP - {""}


_COMMON = set("""additionally also however whereas while although though compared versus vs than more less lower higher
increased decreased reduced similar significant significantly nonsignificant reported reports showed shows found finds
observed associated association may might suggest suggests suggested indicate indicates demonstrated demonstrates being
have has had been were was are is be study studies trial trials analysis analyses patients participants group groups
respectively overall including include included within among across between during after before per""".split())


def _revision_ok(original, revised, evidence_text):
    """Accept a verifier rewrite if every added word is common or present in the cited evidence, and every added
    number occurs in the evidence (blocks invented entities such as a swapped trial name)."""
    ev_tok = _content_tokens(evidence_text)
    new = _content_tokens(revised) - _content_tokens(original)
    if any(w not in _COMMON and w not in ev_tok for w in new):
        return False
    return not unsupported_numbers(revised, evidence_text + " " + original)


_deletion_only = None  # superseded by _revision_ok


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


def _cards_by_paper(cards):
    """Map input: one header per paper (identity, design, year, journal, title, study PICO), then its cards."""
    groups = {}
    for c in cards:
        groups.setdefault(c["id"].split(".")[0], []).append(c)
    blocks = []
    for pid, cs in groups.items():
        c0, s = cs[0], cs[0]["study"]
        ident = f"PMID {c0['pmid']}" if c0.get("pmid") else c0.get("pmcid", "")
        head = (f"[{pid}] {s.get('label') or c0['paper_key']} — {s.get('design', '')} — {c0.get('year') or ''} — {ident}\n"
                f"  title: {clip(c0.get('title', ''), 200)}")
        pico = "; ".join(f"{k}: {clip(s.get(v, ''), 140)}" for k, v in
                         [("population", "population"), ("intervention", "intervention_or_exposure"),
                          ("comparator", "comparator"), ("follow-up", "follow_up")] if s.get(v))
        lines = [head] + ([f"  study: {pico}"] if pico else [])
        for c in cs:
            lines.append(f"  [{c['id']}] (facets {', '.join(c['facets']) or '-'}) {c['claim']}" +
                         (f" | effect: {c['effect']}" if c.get("effect") else ""))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


SECONDARY_TITLE = re.compile(
    r"\b(analys[ie]s|insights?|secondary|post[- ]?hoc|subgroups?|pooled|patient[- ]level|according to|by baseline|"
    r"cost[- ]effectiveness|quality of life|health status|sub-?stud(?:y|ies)|exploratory|pre-?specified|"
    r"rationale|design of|protocol|baseline characteristics|long-term follow-up|extension|in relation to)\b", re.I)
TOP_JOURNALS = ("new england journal of medicine", "n engl j med", "lancet", "jama", "bmj")


REGISTRY_PATTERNS = ("{} clinicaltrials gov", "{} study clinicaltrials gov", "{} trial clinicaltrials gov",
                     "{} randomized clinical trial", "{} current controlled trials")


def _study_names(plan, cards=None):
    """Named studies of the question that carry an acronym-like token (EARLY-AF, DAPA-HF, IFM 2009, STOP AF First).
    Descriptive stand-ins such as '2017 Chinese trial' are not names a paper would print, so they are skipped."""
    out = set()
    for e in plan.get("entity_expansions", []):
        n = (e.get("entity") or "").strip()
        if not e.get("named_study") or not n or len(n.split()) > 5:
            continue
        nn = re.sub(r"[^a-z0-9]+", " ", n.lower()).strip()
        if len(nn) >= 3 and re.search(r"[A-Z]{2,}", n) and nn not in _NAME_STOP:
            out.add(n)
    return out


_NAME_STOP = {"rct", "hr", "ci", "or", "rr", "covid 19", "sars cov 2", "hiv", "usa", "uk", "fda", "nct"}


def _named_mismatch(text, cids, cards_by_id, packets_by_key, names):
    """Study names the sentence mentions that none of its cited papers reports in its card label, title or packet."""
    sent = " " + re.sub(r"[^a-z0-9]+", " ", text.lower()) + " "
    blobs = []
    for cid in cids:
        c = cards_by_id.get(cid) or {}
        pk = packets_by_key.get(c.get("paper_key")) or {}
        blob = " ".join([(c.get("study") or {}).get("label") or "", c.get("title") or "", pk.get("title") or ""] +
                        [u["text"] for u in pk.get("units", [])])
        blobs.append(" " + re.sub(r"[^a-z0-9]+", " ", blob.lower()) + " ")
    bad = []
    for n in names:
        nn = " " + re.sub(r"[^a-z0-9]+", " ", n.lower()).strip() + " "
        if nn in sent and blobs and not any(nn in b for b in blobs):
            bad.append(n)
    return bad


def _primary_score(doc, ncts, earliest):
    """Heuristic likelihood that a candidate is the primary results report of a named trial."""
    title = doc.get("title") or ""
    pt = " ".join(doc.get("pub_types") or [])
    b = 0.0
    if "Randomized Controlled Trial" in pt or "Clinical Trial" in pt:
        b += 1.5
    if not SECONDARY_TITLE.search(title):
        b += 2.0
    if any(n in (doc.get("abstract") or "") for n in ncts):
        b += 2.0
        if earliest and doc.get("year") == earliest:
            b += 1.5
    if (doc.get("journal") or "").lower().startswith(TOP_JOURNALS):
        b += 1.0
    if "Review" in pt or "Meta-Analysis" in pt:
        b -= 2.0
    if re.search(r"\b(rationale|design of|protocol)\b", title, re.I):
        b -= 3.0
    return b


class Pipeline:
    def __init__(self, llm, retriever, reranker, cfg=None):
        self.llm, self.ret, self.rr = llm, retriever, reranker
        self.cfg = dict(n_candidates=200, n_read=30, per_facet=3, per_entity=2, n_passages=6, max_units=60,
                        followup=True, n_read_followup=8, think_map=False, think_write=False,
                        verify=True, max_read_tokens=3000, rerank_threads=None, anchors=True)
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
            # registry-line phrases ('EARLY-AF ClinicalTrials.gov number', 'The STRENGTH Randomized Clinical Trial'):
            # exact token order makes acronyms made of common words findable and marks reports of that study
            if self.cfg.get("registry_phrases", True):
                docs = {k: d for k, _, d in cands + extra}
                for pat in REGISTRY_PATTERNS:
                    for h in self.ret.phrase_search(pat.format(e["entity"]), 10):
                        d = docs.get(h["pmid"])
                        if d is None:
                            have.add(h["pmid"]); extra.append((h["pmid"], 0.0, h)); docs[h["pmid"]] = d = h
                        d.setdefault("_registry_of", [])
                        if e["entity"] not in d["_registry_of"]:
                            d["_registry_of"].append(e["entity"])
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
            years = [cands[i][2].get("year") for i in range(len(cands))
                     if any(n in (cands[i][2].get("abstract") or "") for n in ncts) and cands[i][2].get("year")]
            earliest = min(years) if years else None

            def bonus(i, e=e, ncts=ncts, earliest=earliest):
                d = cands[i][2]
                b = _primary_score(d, ncts, earliest)
                if e.get("year") and d.get("year") and abs(d["year"] - e["year"]) <= 1:
                    b += 1.5
                if e["entity"] in (d.get("_registry_of") or []):
                    b += 3.0
                return b
            top = max(es) if es else 0.0
            on_topic = [i for i in range(len(cands)) if es[i] >= top - 5.0]
            # primary-report likelihood first (cross-encoder scores saturate for on-topic papers), entity CE breaks ties
            for i in sorted(on_topic, key=lambda i: (-round(bonus(i) * 2) / 2, -es[i]))[: self.cfg["per_entity"]]:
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
        body = _cards_by_paper(cards)
        system, schema = (P.MAP_SYSTEM, P.MAP_SCHEMA) if self.cfg["anchors"] else (P.MAP_SYSTEM_NOANCHOR, P.MAP_SCHEMA_NOANCHOR)
        msgs = [{"role": "system", "content": system},
                {"role": "user", "content": f"Question: {question}\n\nFacets:\n{_facet_list(plan)}\n\nEvidence cards:\n{body}"}]
        return await self.llm.chat(msgs, schema=schema, max_tokens=6000 if self.cfg["think_map"] else 3000,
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
            text = CARD_MARK.sub("", s.get("text", "")).strip()
            if text and cs and not META.search(text):
                sents.append(dict(text=text, cards=cs))
        return sents, out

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
        cards = [c for c in all_cards if not _hard_reject(c["num_flags"])]
        tr["cards_rejected"] = [c for c in all_cards if _hard_reject(c["num_flags"])]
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
            new_cards = [c for _, cs in reads2 for c in cs if not _hard_reject(c["num_flags"])]
            tr["cards_rejected"] += [c for _, cs in reads2 for c in cs if _hard_reject(c["num_flags"])]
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
        draft, write_raw = await self.write(qid, question, plan, emap, cards) if cards else ([], None)
        mark("write", t)
        tr["draft"] = draft
        tr["write_raw"] = write_raw
        cards_by_id = {c["id"]: c for c in cards}
        packets_by_key = {pk["key"]: pk for pk in packets}
        final = draft
        if self.cfg["verify"] and draft:
            t = time.time()
            verdicts = await asyncio.gather(*[self.verify(qid, question, s, cards_by_id, packets_by_key) for s in draft])
            mark("verify", t)
            tr["verify"] = verdicts
            final = []
            used_elsewhere = {}
            for x in draft:
                for c in x["cards"]:
                    used_elsewhere[c] = used_elsewhere.get(c, 0) + 1
            for s, v in zip(draft, verdicts):
                rev = (v.get("revised") or "").strip()
                ev_text = " ".join(self._excerpt_block(cards_by_id[c], packets_by_key) for c in s["cards"])
                if v.get("verdict") in ("supported", "error"):
                    s["verify_action"] = "keep"
                    final.append(s)
                elif rev and not META.search(rev) and _revision_ok(s["text"], rev, ev_text):
                    final.append(dict(text=rev, cards=s["cards"], revised_from=s["text"], verify_action="revise"))
                else:  # objection without an acceptable rewrite: fall back to the cited cards' validated claims
                    alt = [c for c in s["cards"] if used_elsewhere.get(c, 0) <= 1 and not _hard_reject(cards_by_id[c]["num_flags"])][:2]
                    for c in alt:
                        final.append(dict(text=cards_by_id[c]["claim"], cards=[c], revised_from=s["text"], verify_action="card_fallback"))
                    if not alt:
                        s["verify_action"] = "drop"
        if self.cfg.get("identity_guard", True) and final:
            # a sentence that names a study none of its cited papers reports (label, title or packet text) binds
            # another study's result to that name: drop it (deterministic; the reader's own labels stay intact)
            names = _study_names(plan, cards)
            kept = []
            for s in final:
                bad = _named_mismatch(s["text"], s["cards"], cards_by_id, packets_by_key, names)
                if bad:
                    s["verify_action"] = "identity_drop"
                    s["identity_mismatch"] = bad
                    tr.setdefault("identity_drops", []).append(dict(text=s["text"], cards=s["cards"], names=bad))
                else:
                    kept.append(s)
            final = kept
        if not final and cards:  # never deliver an empty answer when usable evidence exists
            tr["empty_fallback"] = True
            seen = set()
            for kp in emap.get("key_points", [])[:6]:
                cid = next((c for c in kp["cards"] if c in cards_by_id and c not in seen), None)
                if cid:
                    seen.add(cid)
                    final.append(dict(text=cards_by_id[cid]["claim"], cards=[cid], verify_action="empty_fallback"))
        tr["final"] = final
        tr["packets"] = [dict(key=pk["key"], pmid=pk["pmid"], pmcid=pk["pmcid"], title=pk["title"], year=pk["year"],
                              journal=pk["journal"], authors=pk["authors"][:4], fulltext=pk["fulltext"], units=pk["units"])
                         for pk in packets]
        tr["timings"]["total"] = round(time.time() - t0, 2)
        return tr


# -------------------------------------------------------------------- export
_LABEL_GENERIC = {"trial", "trials", "study", "studies", "randomized", "randomised", "controlled", "cohort", "analysis",
                  "secondary", "substudy", "registry", "program", "programme", "the", "a", "an", "phase", "of", "et", "al"}


def _norm_id(s):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).split())


def _study_labels(card, entities):
    """Names a sentence may use for the card's own study: the card label head (e.g. 'STOP AF First') and acronyms
    inside the label, plus named-study entities from the plan that the card label or paper title contains.
    Only distinctive strings (acronym-like or with digits)."""
    out = set()
    lab = (card.get("study") or {}).get("label") or ""
    words = re.split(r"[(\[]", lab)[0].split()
    while words and words[-1].lower() in _LABEL_GENERIC:
        words.pop()
    while words and words[0].lower() in _LABEL_GENERIC:
        words.pop(0)
    head = " ".join(words)
    own = f" {_norm_id(lab)} {_norm_id(card.get('title'))} "
    named = [e for e in entities if e and f" {_norm_id(e)} " in own]
    for cand in [head] + re.findall(r"\b[A-Z][A-Za-z0-9]*[A-Z0-9][A-Za-z0-9\-]*\b", lab) + named:
        cand = (cand or "").strip()
        if len(_norm_id(cand)) >= 3 and (re.search(r"[A-Z]{2,}", cand) or re.search(r"\d", cand)):
            out.add(cand)
    return out


def _identity_units(sentence, card, pk, used, entities, cap=2):
    """Unit ids from the cited paper that name the study the sentence names, when the current excerpt does not.
    Keeps excerpts verbatim: only whole packet units are added (e.g. an NEJM '(Funded by ...; ACRONYM
    ClinicalTrials.gov number ...)' line or a methods sentence naming the trial)."""
    sent = f" {_norm_id(sentence)} "
    have = f" {_norm_id(' '.join(u['text'] for u in pk['units'] if u['id'] in used))} "
    added = []
    for lab in sorted(_study_labels(card, entities), key=len, reverse=True):
        ln = _norm_id(lab)
        if f" {ln} " not in sent or f" {ln} " in have:
            continue
        hits = [u for u in pk["units"] if f" {ln} " in f" {_norm_id(u['text'])} " and u["id"] not in used]
        if not hits:
            continue
        hits.sort(key=lambda u: (0 if re.search(r"clinicaltrials|funded by|registration|registered", u["text"], re.I) else 1,
                                 0 if u.get("src") == "abstract" else 1, len(u["text"])))
        added.append(hits[0]["id"])
        have += f" {_norm_id(hits[0]['text'])} "
        if len(added) >= cap:
            break
    return added


def to_submission(tr, team_id="medharness", submission_id="v2", identity_units=True):
    packets = {pk["key"]: pk for pk in tr["packets"]}
    cards = {c["id"]: c for c in tr["cards"]}
    plan = tr.get("plan") or {}
    entities = [e.get("entity", "") for e in plan.get("entity_expansions") or [] if e.get("named_study")]
    refnum, used_units = {}, {}
    entries, body = [], []
    tr.setdefault("export", {})["identity_units"] = []
    for i, s in enumerate(tr["final"], 1):
        nums = []
        for cid in s["cards"]:
            c = cards[cid]
            key = c["paper_key"]
            n = refnum.setdefault(key, str(len(refnum) + 1))
            used_units.setdefault(key, set()).update(c["evidence"] + c["context"])
            if identity_units and key in packets:
                extra = _identity_units(s["text"], c, packets[key], used_units[key], entities)
                if extra:
                    used_units[key].update(extra)
                    tr["export"]["identity_units"].append(dict(sentence=i, paper=key, units=extra))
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
