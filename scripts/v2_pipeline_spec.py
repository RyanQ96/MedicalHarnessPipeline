"""Build docs/v2/diagram/pipeline_spec.json: every stage of the v2.1h runtime pipeline (what it does, deterministic rules,
LLM prompt + schema, model, parameters, code refs, per-question cost, a worked example) plus resources and offline eval.
Prompts/schemas/cfg are read from the code itself; descriptions are written against commit 485eaa8b (v2.1h); code line
numbers are looked up in the source when the spec is built."""
import json
import re
import statistics
import subprocess
from pathlib import Path

import sys
ROOT = Path("/home/qiurui96/MedicalHarness")
sys.path.insert(0, str(ROOT))
from spark2 import prompts as P  # noqa: E402

RUN = ROOT / "runs/v2-heldout40-v21h"
EX_RUN = ROOT / "runs/v2-dev34-r1h"
EX = EX_RUN / "traces/W16_EXT_02.json"
commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()


def ln(pattern, path="spark2/pipeline.py"):
    """1-based line of the first source line matching the regex (so code refs follow the code)."""
    for i, line in enumerate((ROOT / path).read_text().splitlines(), 1):
        if re.match(pattern, line):
            return i
    raise SystemExit(f"code ref not found: {pattern} in {path}")


def ref(name, pattern, path="spark2/pipeline.py"):
    return f"{path}:{name} (l.{ln(pattern, path)})"


def span(name, start, end, path="spark2/pipeline.py"):
    return f"{path}:{name} (l.{ln(start, path)}-{ln(end, path)})"

summ = json.load(open(RUN / "summary.json"))
nq = summ["questions"]
by = summ["usage"]["by_stage"]
st = summ["stage_timings"]


def med(stage):
    v = [x.get(stage) for x in st.values() if x.get(stage) is not None]
    return round(statistics.median(v), 1) if v else None


def cost(tag):
    b = by.get(tag, {})
    return dict(calls_per_q=round(b.get("calls", 0) / nq, 2), prompt_tok_per_q=round(b.get("prompt_tokens", 0) / nq),
                completion_tok_per_q=round(b.get("completion_tokens", 0) / nq))


tr = json.load(open(EX))
pk = {p["key"]: p for p in tr["packets"]}
ex_cards = [c for c in tr["cards"] if c["paper_key"] in ("33197159", "33197158")][:3]
ans = [json.loads(l) for l in open(EX_RUN / "answers.jsonl") if json.loads(l)["metadata"]["info_need_id"] == "W16_EXT_02"][0]

examples = {
    "question": tr["question"],
    "plan": {k: tr["plan"][k] for k in ("question_type", "answer_shape", "facets", "entity_expansions", "queries", "year_min", "year_max")},
    "candidates": [dict(key=c["key"], ce=c["ce"], chosen=c["chosen"], year=c["year"], title=c["title"]) for c in tr["candidates"]
                   if c["key"] in ("33197159", "33197158", "33728429", "35444809", "36342178")],
    "n_candidates": len(tr["candidates"]), "n_chosen": sum(c["chosen"] for c in tr["candidates"]),
    "packet": dict(key="33197159", title=pk["33197159"]["title"], units=pk["33197159"]["units"]),
    "reader_output": [r["out"] for r in tr["reads"] if r["key"] == "33197159"][0],
    "cards": ex_cards,
    "map": {k: tr["map"][k] for k in ("notes", "anchor_papers", "facet_status", "key_points", "conflicts", "missing", "followup_queries")},
    "draft_verify": [dict(draft=s["text"], cards=s["cards"], verdict=v.get("verdict"), problems=v.get("problems", "")[:400],
                          revised=v.get("revised", "")) for s, v in zip(tr["draft"], tr["verify"])],
    "final": [dict(text=s["text"], cards=s["cards"], action=s.get("verify_action")) for s in tr["final"]],
    "export": ans,
    "candidates_note": "Selected rows (v2.1h run r1h). The EARLY-AF primary report 33197159 is not in the RRF top 200 (rrf 0 in the trace): it was appended after the cut as a named-study extra (the registry-line phrase search 'EARLY-AF ClinicalTrials.gov') and picked by a named-study slot. v2.0, without registry phrases, never read it.",
    "packet_note": "Packet of PMID 33197159 (abstract only; no whitelisted full text). The last unit, S13, is the registry line that names the trial.",
    "cards_note": "Cards after the deterministic checks. Every EARLY-AF card carries S13, the registry line that names the trial, as its identity unit (last context id). Under v2.1e these cards had no S13: PubMed lists the collective author 'EARLY-AF Investigators', which v2.1e mistook for a surname (collective-author bug, fixed in v2.1f).",
    "final_note": "All four draft sentences survive: three verified as supported (keep) and the safety comparison, judged partially supported, replaced by the verifier's rewrite (revise). The agreement sentence 'Both EARLY-AF and STOP AF First favored ...' is kept now; under v2.1e (run r1e) it was dropped because neither card printed its trial name (no identity unit, collective-author bug), so the verifier objected to the names and keep_name could not fire. Because the cards' own identity units already print both names, the export adds no sentence-level identity unit here.",
    "timings": tr["timings"],
}

cfg_defaults = dict(n_candidates=200, n_read=30, per_facet=3, per_entity=2, n_passages=6, max_units=60, followup=True,
                    n_read_followup=8, think_map=False, think_write=False, verify=True, max_read_tokens=3000, anchors=True,
                    registry_phrases=True, label_check=True, identity_guard=True, max_narrative_reviews=10)

QWEN = "Qwen3.5-35B-A3B (FP8) on SGLang 1.0.0 · JSON-schema constrained decoding (xgrammar) · temperature 0 · thinking off"
nodes = []


def node(**kw):
    nodes.append(kw)


node(id="question", lane="runtime", kind="io", title="Question", short="SPARK info need",
     summary="One SPARK Task 2 information need (free text). Questions run concurrently (34-40 in flight); each question runs the stages below independently.",
     inputs=["info_need_id, info_need (JSONL row)"], outputs=["question string → Plan"],
     rules=["spark2/run.py runs questions concurrently (--concurrency, default 16; 34-40 used in batch runs) with at most --max-inflight 384 concurrent LLM requests.",
            "A question that raises is recorded under summary.failures and gets no export row (v2.1d added fallbacks so a single failed call no longer loses the question)."],
     code=["spark2/run.py"], example="question")

node(id="plan", lane="runtime", kind="llm", title="1 · Plan", short="facets, named studies, BM25 queries",
     summary="One LLM call decomposes the question: question type, answer shape, 2-8 facets in the question's own terms, entities, expansions of every study the question names or identifies (content words, year), and 6-10 BM25 keyword queries.",
     inputs=["question"], outputs=["plan JSON: question_type, answer_shape, facets[f1..], entities, entity_expansions[{entity, expansion, content_query, year, named_study}], queries, year_min/year_max"],
     rules=["Facet ids are renumbered f1..fn after the call.",
            "Failure handling (v2.1d): if the call fails (e.g. degenerate output truncated at max tokens on all 3 attempts), one brief re-plan with a changed user message ('at most 6 facets, 4 expansions, 8 short queries', max_tokens 3000, 2 attempts); if that fails too, a minimal plan: one facet = the question, queries = [question], no entities.",
            "LLM client (spark2/llm.py, used by every LLM stage): at most 3 attempts per call (the brief re-plan: 2). HTTP errors, unparsable JSON and finish_reason=length all count as failed attempts; only a length stop grows max_tokens ×1.6 for the next attempt (2048 → 3276 → 5241); between attempts the client sleeps min(8, 1.5^attempt) s."],
     prompt="PLAN_SYSTEM", schema="PLAN_SCHEMA", user_template="Question: {question}",
     model=QWEN, params=dict(max_tokens=2048, temperature=0, thinking=False),
     code=[ref("Pipeline.plan", r"    async def plan\("), "spark2/prompts.py:PLAN_SYSTEM", "spark2/llm.py:LLM.chat"],
     cost=cost("plan"), time_median_s=med("plan"), example="plan")

node(id="retrieve", lane="runtime", kind="retrieval", title="2 · Candidate retrieval", short="multi-query BM25 + RRF",
     summary="Every plan query plus the raw question is run against two BM25 indexes; per (query, index) rankings are fused at article level with reciprocal-rank fusion. The top 200 articles become candidates.",
     inputs=["plan.queries + question", "year_min/year_max"], outputs=["~200 candidate articles (PMID or PMCID) with their PubMed records"],
     rules=["Per query: PubMed article index top 80 (fields title^2, abstract, mesh^1.5, English stemming; year-range filter when the plan sets year_min/year_max) and PMC full-text passage index top 100 (text + section^0.5), aggregated to the article.",
            "Query text is lowercased and stop-worded (medharness.index.terms); quotes are stripped, so ordinary queries are bag-of-words.",
            "RRF: score(article) = Σ over (query, index) rankings of 1/(60 + rank), each article counted once per ranking.",
            "Retracted publications are excluded; PMC-only hits are mapped back to their PubMed record when one exists; year filter re-applied to PMC-only hits.",
            "Keep the top n_candidates = 200 (in the follow-up round, already-read papers are excluded).",
            "Bottleneck (batch runs): every in-flight question runs steps 2-5 in a thread of Python's default pool (32 threads on this host, so 8 of 40 questions wait for a thread); the main multi-query BM25 searches of all questions share one 24-thread pool (named-study, registry, NCT and packet passage searches run in the question's own thread); all cross-encoder passes share one locked model (step 3). In the held-out run all 40 plans finished within 12.9 s of each other, yet steps 2-5 took 40-131 s per question (6 s only for the question whose plan finished first, 1.8 s ahead of the rest; 2-5 s in small 2-3-question smoke runs): mostly queueing, not per-question compute."],
     model="Tantivy 0.27 BM25 (no neural retriever)", params=dict(k_pubmed=80, k_pmc=100, rrf_k=60, n_candidates=200),
     code=["spark2/search.py:Retriever.multi_search (l.62)", "medharness/index.py:Index.search", ref("Pipeline._retrieve_sync", r"    def _retrieve_sync\(")],
     time_median_s=med("retrieve"),
     time_note="This timer wraps the whole _retrieve_sync call (steps 2-5: retrieval, named-study search, cross-encoder, selection, packets), including the queueing described in the Rules tab.",
     example="candidates")

node(id="named", lane="runtime", kind="retrieval", title="2b · Named-study search", short="registry phrases, content query, NCT backfill",
     summary="Extra candidates for each study the plan marks named_study: a BM25 content query (±1 year around the planner's guessed year, when it gives one), exact registry-line phrase queries (new in v2.1), and NCT-number backfill. Extras are appended after the top-200 cut and can be selected.",
     inputs=["plan.entity_expansions (named_study = true)", "candidates"], outputs=["extra candidates; '_registry_of' marks on records whose title or abstract contains a registry-line phrase (existing candidates are marked too)"],
     rules=["Content query: content_query (or the expansion text if it is empty), ordinary BM25 pubmed_search, top 25, only new hits kept. The [year-1, year+1] window applies only when the planner gave the entity a year (2 of 70 held-out named entities had none, so no year filter).",
            "Registry-line phrases (v2.1a): exact token-order phrase queries over title+abstract, top 10 each: '<NAME> ClinicalTrials.gov', '<NAME> study ClinicalTrials.gov', '<NAME> trial ClinicalTrials.gov', '<NAME> randomized clinical trial', '<NAME> current controlled trials'. Acronyms made of common words (EARLY-AF → 'early af') become findable: the NEJM/Lancet line '(Funded by ...; EARLY-AF ClinicalTrials.gov number ...)' and JAMA titles '... The STRENGTH Randomized Clinical Trial'. Hits get _registry_of = [entity].",
            "NCT backfill: NCT ids found in ≥ 2 records (candidates plus extras already added) whose title+abstract contains every name token longer than 2 characters (lowercase substring test: for EARLY-AF only 'early' is required, which also matches 'yearly'; a name with no such token gets no backfill). The top 2 ids are searched with ordinary BM25 (top 15) and a hit is kept only if its abstract contains the id.",
            "None of these three searches applies the plan's year_min/year_max (the main retrieval does). Example: in the v2.1e held-out run W11_EXT_09 (year range 2024) received 18 extras outside it (11 from 2023, 7 from 2025); 7 of them were chosen and read, none cited (the final answer cites only 2024 papers). No v2.1h held-out plan set a year range.",
            "Runs only in round 1 (the follow-up round has no named-study search).",
            "Effect on dev (from r1a): STRENGTH and EARLY-AF entered as registry-phrase extras; DELIVER (already in the main top 200 in v2.0 but never selected) was selected by a named-study slot thanks to its registry mark; BELINDA's report was registry-marked (in the top 200 in r1a-r1b, a registry-phrase extra in r1c) but not picked in round 1 of r1a-r1c — the follow-up round read it each time (the map listed BELINDA EFS/ORR as missing) and the answers cited it; later a named-study slot picked it in round 1 only in r1e and r1h, the follow-up read it in r1g2 and r1h2, and r1f and r1g never read it. So STRENGTH, EARLY-AF and DELIVER are read in every dev run from r1a on, BELINDA's report in all but r1f and r1g."],
     model="Tantivy BM25 (content query, NCT backfill) + exact phrase queries (registry lines only)", params=dict(content_k=25, registry_k=10, nct_k=15),
     code=[ref("Pipeline._named_study_candidates", r"    def _named_study_candidates\("), ref("REGISTRY_PATTERNS", r"REGISTRY_PATTERNS"), "spark2/search.py:Retriever.phrase_search (l.28)"],
     example="candidates")

node(id="rerank", lane="runtime", kind="model", title="3 · Cross-encoder rerank", short="MedCPT relevance scores",
     summary="MedCPT cross-encoder scores every candidate's title+abstract against the question plus all entity expansions, against each facet, and against each named study.",
     inputs=["candidates (title + abstract)", "question, facets, entity expansions"], outputs=["q_scores (question), f_scores (per facet), es (per named entity)"],
     rules=["Query for q_scores = question + ' ' + the expansion text of all entity_expansions, named or not (truncated to 300 chars).",
            "One scoring pass per facet (facet 'need' text) and per named entity ('ENTITY: expansion').",
            "Scores saturate around 15-16 for on-topic papers, which is why selection uses bonuses and bands rather than raw score order alone.",
            "Bottleneck: one Reranker instance on cuda:0 (which also hosts SGLang replica 0) is shared by all in-flight questions, and Reranker.score holds a lock for a whole pass, so the 1 + #facets + #named passes of every question run strictly one at a time. Waiting for the lock counts toward the step 2-5 time. cfg.rerank_threads exists but is never read."],
     model="ncbi/MedCPT-Cross-Encoder (fp16, CUDA, batch 64, max_len 512) — the only non-LLM neural model",
     params=dict(batch=64, max_len=512, device="cuda:0"), code=["spark2/search.py:Reranker (l.141)", "spark2/pipeline.py:Pipeline._retrieve_sync"])

node(id="select", lane="runtime", kind="code", title="4 · Selection (30 papers)", short="named-study slots, facet slots, evidence-level fill",
     summary="Deterministic slot filling: likely primary reports of each named study first, then the best papers per facet, then overall relevance with an evidence-level tie-break and a cap on narrative reviews, until n_read = 30 papers are chosen.",
     inputs=["candidates + q_scores, f_scores, es"], outputs=["chosen papers: 30 in every recorded run (follow-up round: target 8)"],
     rules=["Named-study slots (per_entity = 2 per entity, up to 8 entities): consider the on-topic band (es ≥ top_es − 5); order by primary-report bonus (rounded to 0.5), then es. Bonus = _primary_score, + 1.5 if the candidate's year is within ±1 of that entity's own year (the planner's guess; no bonus when either year is missing), + 3 if a registry-line hit for this entity.",
            "_primary_score: +1.5 Randomized Controlled Trial / Clinical Trial pub type; +2 title without secondary-analysis words (analysis, post hoc, subgroup, pooled, extension, protocol, ...); +2 if the abstract contains the entity's backfilled NCT id (+1.5 more if it is the earliest such year); +1 NEJM/Lancet/JAMA/BMJ (journal name normalized, leading 'The' stripped: v2.1b bug fix); −2 Review or Meta-Analysis; −3 'rationale / design of / protocol' in title.",
            "Facet slots (per_facet = 3 per facet, up to 8 facets): rank by facet score + 0.5 × question score.",
            "Named-study and facet slots are added without checking n_read, so in principle round 1 could choose up to 40; only the overall fill stops at n_read. Every recorded run chose exactly 30.",
            "Overall fill (v2.1b): rank by question score + 0.75 × evidence level for candidates within 2 points of the top question score. Level +1 only for an exact pub type in {Meta-Analysis, Systematic Review, Randomized Controlled Trial, Practice Guideline, Guideline, Clinical Trial, 'Clinical Trial, Phase III', Multicenter Study} (Phase I/II/IV, Controlled or Pragmatic Clinical Trial get 0 unless co-tagged), −1 for (narrative) Review, 0 otherwise.",
            "Narrative-review cap (10): enforced during the overall fill only; reviews already picked by named-study or facet slots count toward it but are not removed (observed maximum: exactly 10).",
            "Follow-up round: no named-study slots; facet slots use the map's 'missing' texts (3 each, not capped by n_read_followup)."],
     params=dict(n_read=30, per_entity=2, per_facet=3, max_narrative_reviews=10, n_read_followup=8),
     code=[ref("Pipeline._retrieve_sync", r"    def _retrieve_sync\("), ref("_primary_score", r"def _primary_score\(")], example="candidates")

node(id="packet", lane="runtime", kind="code", title="5 · Reading packets", short="numbered verbatim sentences",
     summary="Each chosen paper becomes a packet of numbered verbatim sentences: the PubMed abstract split into sentences plus up to 6 full-text passages from the PMC whitelist chosen by in-article BM25 for the question and facets.",
     inputs=["chosen paper records"], outputs=["packet: header (PMID, PMCID, year, journal, authors, publication types, title) + units S1..Sn (≤ 60)"],
     rules=["Abstract: structured labels ('METHODS:') are stripped from the text and kept as section names; every unit is a verbatim substring of the stored record (this is what makes excerpts verbatim).",
            "Full text only for whitelisted PMCIDs (530,933 articles): top passages of kinds 'p' (paragraph) and 'fig' (figure caption) for the focus query = question + facet texts, up to n_passages = 6 (searching 10), split into sentences.",
            "Last resort: if a whitelisted article still has no units after the abstract and focus-query steps, 6 passages of any kind are taken with the generic query 'abstract background methods results conclusion' (never triggered in the held-out run).",
            "Deduplicate sentences, cap at max_units = 60, number S1..Sn.",
            "A chosen paper whose packet has no units (no abstract, no p/fig passages: typically title-only letters or comments) is dropped and not replaced; ranks are renumbered. Held-out: 1,180 packets for 1,200 slots; 9 of 40 questions read fewer than 30 papers (W11_EXT_03 read 23: four Lancet correspondence records, a letter and its reply, and an abstract-less German article)."],
     params=dict(n_passages=6, max_units=60), code=["spark2/search.py:Retriever.packet (l.105)", "spark2/text.py:abstract_units", ref("Pipeline._retrieve_sync", r"    def _retrieve_sync\(")], example="packet")

node(id="read", lane="runtime", kind="llm", title="6 · Read → evidence cards", short="one LLM call per paper (≈30 in parallel)",
     summary="Per paper, the LLM states the paper's own study identity and PICO, then up to 6 results that bear on the facets, each anchored to the sentence ids that state it (evidence) and the ids that support its conditions (context).",
     inputs=["question, facet list ('f1: need' lines), and the paper text built by code: a 3-line header ('PMID: … | PMCID: … | Year: … | Journal: …', 'First author: … | Publication types: … (first 6)', 'Title: …'), then the units with a '[section]' line whenever the section changes and 'S7: sentence' lines (≤ 60). The header gives the model the metadata for its fallback label ('Smith 2020 cohort') and the design."],
     outputs=["study {design (14-way enum), label, population, intervention_or_exposure, comparator, follow_up}; findings [{evidence ids, claim, context ids, effect, outcome, direction, facets}] (≤ 6)"],
     rules=["Schema property order makes the model pick evidence ids before writing the claim (constrained decoding writes fields in order).",
            "A failed read (after retries) skips only that paper.",
            "Since v2.1b the prompt allows 1-2 central conclusions from a review/meta-analysis/guideline that directly addresses a facet, asks to keep hedges and analysis-set clauses, and to prefer abstract numbers when abstract and full text disagree. On dev34 round 1, zero-finding reads fell from 499/991 (v2.0) to 350/998 (r1b), but r1b also changed selection; on papers read in both runs the drop was 279 → 203.",
            "Many reads still yield nothing: in the held-out v2.1e run 525 of 1,171 round-1 reads (45%) returned no findings (v2.0: 623 of 1,153)."],
     prompt="READ_SYSTEM", schema="READ_SCHEMA", user_template="Question: {question}\n\nFacets:\nf1: {need}\nf2: {need}\n...\n\nPaper:\nPMID: {pmid} | PMCID: {pmcid} | Year: {year} | Journal: {journal}\nFirst author: {surname} | Publication types: {first 6 pub types}\nTitle: {title}\n[{section}]\nS1: {sentence}\nS2: {sentence}\n...",
     model=QWEN, params=dict(max_tokens=3000, temperature=0, thinking=False),
     code=[ref("Pipeline.read", r"    async def read\("), ref("_paper_text", r"def _paper_text\("), "spark2/prompts.py:READ_SYSTEM"],
     cost=cost("read"), time_median_s=med("read"), example="reader_output")

node(id="cards", lane="runtime", kind="code", title="6b · Card checks", short="label validation, identity unit, number check",
     summary="Deterministic post-processing turns findings into evidence cards. Per finding: ids not in the packet are discarded, removed (unvalidated) study names are replaced in the claim, evidence is repaired for numbers, and the unit naming the study is attached. Cards with unsupported result numbers are then rejected over all cards.",
     inputs=["reader output + packet"], outputs=["cards [{id, paper metadata (PMID, PMCID, year, title — attached by code, never by the model), study, facets, claim, effect, outcome, direction, evidence, context, num_flags, repaired}]"],
     rules=["Validity: evidence/context ids the packet does not contain are discarded and context ids repeating evidence are removed; a finding with no valid evidence id or an empty claim gives no card, so every card cites at least one verbatim packet sentence. Facets are filtered to the plan's facet ids. Card id = P{position of the packet in the read list}.F{position of the finding} (skipped findings leave gaps; follow-up papers continue the P numbering).",
            "Label validation (v2.1b; reworked in v2.1f-h): every acronym-like token of ≥ 3 characters in each label part must appear in the paper's title, units or collective authors, or in the question, compared as lowercase letter/digit runs ('EORTC1325' matches '(EORTC) 1325'; 'ACCENT II' is checked as 'ACCENT', 'TEMPO 3:4' as 'TEMPO', hyphenated names such as 'ZUMA-7' whole). Design abbreviations (ITC, NMA, MAIC, IPDMA, MITT, ITT, RWE, QALY, ...) and roman numerals are never study names. A label part that fails is removed (a failed head is rebuilt as 'FirstAuthor Year design'), and the removed phrase is replaced by 'FirstAuthor Year' inside the card claims. Removed 'ACCENT II' from the SONIC report on dev.",
            "Fixed in v2.1f (collective authors): author surnames come only from person authors ('Andrade JG'); a collective author ('EARLY-AF Investigators', 'KEYNOTE-189 Investigators', 'FREEDOM Trial') counts as printed identity. v2.1e took the first token of every author string as a surname, so a collective author exempted the trial acronym and no identity unit was attached: in the v2.1e held-out run 44 carded papers (18 of 40 questions) lost their identity unit, the cause of the W14_EXT_02 collapse (81.3 → 0; 92.3 with v2.1f, 100 with v2.1g).",
            "Known gap (label validation precision): an acronym the paper only spells out is not recognized, so a correct name can still be removed (e.g. 'DPP' when the abstract says 'Diabetes Prevention Program', 'ATCC' for 'American Type Culture Collection'). In the v2.1h dev run r1h, 17 reads lost a label part: 2 were wrong trial names (ACCENT II on the SONIC report, MRC Myeloma IX on another myeloma trial), about half descriptive phrases, the rest spelled-out names of this kind.",
            "Identity unit (v2.1b; picker rewritten in v2.1g-h): for the label head first, then each parenthetical part with a validated name, the packet unit that prints that study name is appended to every card's context, so the verifier and the export see who the study is. Keys: the acronym plus the following name words ('CLEAR Outcomes', 'JAVELIN Bladder 100', 'TEMPO 4:4'; 'OPERA I/II' gives one key per number), then the acronym plus number tokens only; a name with a number (not a year) right after the acronym never falls back to its bare acronym (TEMPO 4:4 never takes a TEMPO 3:4 sentence; 'JAVELIN Bladder 100' and 'IFM 2009' may fall back to a bare 'JAVELIN' or 'IFM', with the checks below). A bare acronym is accepted only where it is not part of another study's name: the next adjacent word after any parenthetical expansion must not be a different capitalized name word ('CLEAR Harmony', 'SELECT-LIFE', 'SYMPLICITY HTN-3'; phase numerals, registry phrases such as 'Current Controlled Trials', population words and endpoint abbreviations are allowed) and the previous adjacent word must not be another all-caps word ('LAST ACT'); a single-word all-caps name must be printed in capitals ('BENEFIT', not 'benefit'). Matching is on normalized letter/digit runs, also across parenthetical expansions ('TEMPO (...) 3-4', 'CALGB (Alliance) 100104'). Preference: a unit where a registry id follows the name within 12 tokens, then abstract units, then more shared label words, then shorter. It is added after the number repair, plays no part in the number check and sits outside the context ≤ 3 cap.",
            "Evidence repair (v2.1f-h): numbers printed in the paper title count as found (every exported excerpt starts with the title). If claim numbers are still missing from the cited units, up to 3 uncited units are picked greedily by how many missing numbers each covers; the reader's own evidence always stays, covering units fill evidence up to 4 and the rest travel as context (v2.1e could cut one of the reader's own ids).",
            "Number check: numbers in the claim (not the effect field) must occur in the title or evidence+context. Parsing handles spelled-out numbers and compounds (split at 'and' unless it follows hundred/thousand: 'Fifty-one and 58' → 51, 58; 'six and twelve' → 6, 12), digit groups with (thin) spaces ('47 000'; a decimal tail also yields the integer, for a sentence period followed by citation numbers), flattened exponents ('10^9/L' ↔ '109/L'), leading decimals ('.017' → 0.017), and ignores digits inside identifiers (GOG-0213, IMpassion130, COVID-19). Claim-side compounds and digit groups count only as their joined value ('One hundred fifty' → 150, so '150' in the evidence supports it); values keep ten significant digits. The ignore list (0, 1, 2, 95, 100, integer years 1950-2030) is applied when comparing; a joined or comma-grouped value is never treated as a year ('1,952 patients' is a count).",
            "Regression check: scripts/v2_replay.py re-runs these checks (and the resolver and the identity guard) with two code versions on the recorded LLM outputs of every past trace. v2.1h vs v2.1g over 700 traces: 9 fewer hard-rejected cards (claim numbers printed in the title), 0 new; the identity unit changed on 117 reads (none to a wrong study), was removed on 55 (51 had matched a design abbreviation, a phase numeral or a sibling trial, 1 a gene construct; 3 were correct units that spell the name out) and added on 15.",
            "Hard reject (in Pipeline.run, over all cards): a card is dropped if unsupported result numbers remain; one small integer ≤ 31 (a duration or count) is tolerated. Rejected cards are kept in the trace (cards_rejected)."],
     code=[ref("Pipeline.read", r"    async def read\("), ref("_validate_label", r"def _validate_label\("), ref("_person_author", r"def _person_author\("), ref("_name_keys", r"def _name_keys\("), ref("_name_hit", r"def _name_hit\("), ref("_identity_unit", r"def _identity_unit\("), ref("_label_chunks", r"def _label_chunks\("), ref("_repair_evidence", r"def _repair_evidence\("), ref("_hard_reject", r"def _hard_reject\("), ref("_numbers", r"def _numbers\(", "spark2/text.py"), ref("unsupported_numbers", r"def unsupported_numbers\(", "spark2/text.py"), "scripts/v2_replay.py", "tests/test_spark2_fixes.py"],
     example="cards")

node(id="map", lane="runtime", kind="llm", title="7 · Evidence map", short="cross-study reasoning, anchors, answer plan",
     summary="One LLM call reasons across all cards grouped by paper: picks 1-4 anchor papers, marks each facet answered/partial/unanswered, builds ordered key points (the prompt asks for one proposition with ≤ 3 cards each), states genuine conflicts, and lists missing facets with follow-up queries.",
     inputs=["question, facets, cards grouped by paper: header [P#] label — design — year — PMID, title, study PICO; then each card's claim and effect"],
     outputs=["notes, anchor_papers [{paper, why}], facet_status, key_points [{point, kind, cards}] (≤ 10), conflicts [{description, cards, reasons}], missing, followup_queries (≤ 4)"],
     rules=["'≤ 3 cards per key point' is a prompt instruction only: the schema has no maxItems on key_points[].cards and post-processing does not cap it (3 of 185 held-out key points carry 4 cards).",
            "Post-processing (in Pipeline.run, once, on the final map — map2 if it replaced the first): a bare paper id (P12) in a key point or conflict is expanded to up to 2 of that paper's cards — since v2.1e the 2 sharing the most stemmed content words with the key-point/conflict text (v2.1b took the first 2); unknown card ids are dropped; key points left without cards are removed (conflicts without cards are kept). Fixes PMT2_1/PMT2_2 whose plans had been empty.",
            "No cards after round 1: the map call is skipped and an empty map with missing = every facet need and followup_queries = plan.queries[:4] forces one follow-up round: a second try on different papers, not a wider search (only the first 4 plan queries, the raw question is not re-queried, round-1 papers are excluded, every facet need is a focus); if it finds cards, map2 builds a normal plan, otherwise write is skipped and the export is empty. This path never fired in a recorded run. Failed map call: an empty map with no follow-up queries (no follow-up), and the writer gets every card.",
            "Prompt rules since v2.1b: key points stated in the cards' own terms (qualifiers, strength), no causal links across cards, ≤ 3 cards per key point, no unrequested reasons for conflicts, at most one recommendation statement unless asked, prefer recent work only when the question asks for it, a single paper may be the only anchor."],
     prompt="MAP_SYSTEM", schema="MAP_SCHEMA", user_template="Question: {question}\n\nFacets:\n{facets}\n\nEvidence cards:\n{_cards_by_paper(cards)}",
     model=QWEN, params=dict(max_tokens=3000, temperature=0, thinking=False, anchors=True),
     code=[ref("Pipeline.evidence_map", r"    async def evidence_map\("), ref("_cards_by_paper", r"def _cards_by_paper\("), span("Pipeline.run", r"        if not cards:  # nothing usable", r"        tr\[\"map\"\] = emap"), "spark2/prompts.py:MAP_SYSTEM"],
     cost=cost("map"), time_median_s=med("map"), example="map")

node(id="followup", lane="runtime", kind="conditional", title="7b · Follow-up round", short="only if the map reports missing facets",
     summary="If the map returns follow-up queries and missing facets, one more retrieval → selection (fill target 8, focus = missing facets) → read round runs; if it yields new cards, the map is rebuilt over all cards (map2).",
     inputs=["map.followup_queries, map.missing"], outputs=["more cards; map2 replaces map (only when there are new cards)"],
     rules=["Trigger: cfg.followup and followup_queries non-empty and missing non-empty. For real maps 'missing' is the binding condition: 18 of 40 held-out first maps had follow-up queries, but only 3 had missing facets.",
            "Two code paths set the inputs: with no cards after round 1 the empty map forces a follow-up (plan queries, all facets as focus); a failed map call clears followup_queries, so it never leads to a follow-up. Neither path occurred in any recorded run.",
            "Retrieval uses the follow-up queries, excludes papers already read, focus texts = missing facets; named-study slots are not used. n_read_followup = 8 is the fill target: facet slots (3 per missing text) are not capped by it, and empty packets are dropped. Across all recorded runs follow-up rounds read 1-12 papers, more than 8 when the map listed 3-4 missing facets (12 with 4 missing in a dev14 round); all 3 held-out v2.1e follow-ups read 8.",
            "map2 runs only if the follow-up reads give at least one card that survives the hard reject; otherwise the first map is kept (the follow-up packets are still added). If map2 fails, the first map is kept."],
     params=dict(n_read_followup=8), code=[span("Pipeline.run", r"        if self.cfg\[\"followup\"\]", r"                mark\(\"map2\"")], model=QWEN + " (for its reads and map2)",
     calls_label="0.55 (in rows 6 and 7)",
     cost_note="In the held-out run the follow-up made 22 Qwen calls (20 reads + 2 map2; W10_EXT_09's 4 follow-up reads gave no card, so no map2) = 0.55 per question averaged over 40; they are counted in the read row (30.0 = 29.5 round 1 + 0.5 follow-up) and the map row (1.05 = 1 + 0.05).",
     time_note=(f"In the held-out run it fired for {sum('followup_read' in x for x in st.values())} of {nq} questions: "
                f"median follow-up retrieval + reading {med('followup_read')}s, median map2 {med('map2')}s (map2 calls are counted in the map row)."),
     time_note_short=f"ran in {sum('followup_read' in x for x in st.values())}/{nq}")

node(id="write", lane="runtime", kind="llm", title="8 · Write", short="answer sentences citing cards",
     summary="One LLM call writes the answer from the plan: one sentence per key point, each citing 1-3 cards (the schema allows up to 4), with numbers and conditions exactly as in the cards.",
     inputs=["question, facets, answer plan (numbered key points with kind and card ids), conflicts, the cards used by the plan (all cards if no plan) with study PICO"],
     outputs=["sentences [{text, cards}] (≤ 14)"],
     rules=["Post-processing: inline card marks such as '[P3.F1]' are stripped; sentences mentioning the evidence base ('cards', 'excerpts', 'provided studies', 'no conflicting evidence was identified') are dropped (META regex); card ids are deduplicated and only valid ones kept; a sentence left without a valid card is dropped.",
            "Prompt rules include: fewest sentences; for named-study / specific-value questions every requested item (3-8 sentences); open questions 3-6 sentences (≈80-160 words), never more than 10; one result per sentence with both arms; keep each card's wording, strength and time window; never attach a question's trial name to another study's card; non-significant → 'no significant difference'; every key point must appear (v2.1c).",
            "If the call fails: empty draft → empty-answer fallback."],
     prompt="WRITE_SYSTEM", schema="WRITE_SCHEMA", user_template="Question: {question}\n\nFacets:\n{facets}\n\nAnswer plan:\n1. (direct_answer) {point}  [cards: P1.F1, P3.F1]\n...\n\nConflicts / uncertainty:\n- {description} (reasons: ...) [cards: ...]\n\nEvidence cards:\n{_card_block(card) for used cards}",
     model=QWEN, params=dict(max_tokens=2500, temperature=0, thinking=False),
     code=[ref("Pipeline.write", r"    async def write\("), ref("_card_block", r"def _card_block\("), "spark2/prompts.py:WRITE_SYSTEM"],
     cost=cost("write"), time_median_s=med("write"), example="draft_verify")

node(id="verify", lane="runtime", kind="llm", title="9 · Verify (per sentence)", short="fact-check against cited excerpts",
     summary="Each draft sentence is checked in parallel against the verbatim units of the cards it cites: list unsupported elements, give a verdict, and if needed a minimal deletion-only rewrite.",
     inputs=["question (context only), the sentence, cited excerpts: per card 'Paper: title (FirstAuthor year; design; PMID)' + its evidence/context units"],
     outputs=["problems, verdict (supported | partially_supported | unsupported), revised"],
     rules=["A failed call returns verdict 'error', which the resolver treats like supported.",
            "Inefficiency (runaway outputs): 20 of 188 held-out verify calls ran to max_tokens = 2048 (1 of them ran to 3276 and 5241 on its retries and failed: verdict 'error', sentence kept). These were runaway generations, not long answers: every first-attempt success used ≤ 2,036 tokens and 18 of the 19 successful retries used 157-1,723, so a retry mostly worked because the generation came out differently, not because of the larger budget (one W17_EXT_03 retry closed at 3,130 tokens, inside the ×1.6 budget). The cut-off attempts were 38% of verify completion tokens and 623 s of request time. A length cap on 'problems' (schema maxLength) or repetition detection would remove the waste; a higher max_tokens would not."],
     prompt="VERIFY_SYSTEM", schema="VERIFY_SCHEMA", user_template="Question (context only): {question}\n\nSentence: {sentence}\n\nCited excerpts:\n{_excerpt_block(card) for each cited card}",
     model=QWEN, params=dict(max_tokens=2048, temperature=0, thinking=False),
     code=[ref("Pipeline.verify", r"    async def verify\("), ref("Pipeline._excerpt_block", r"    def _excerpt_block\("), "spark2/prompts.py:VERIFY_SYSTEM"],
     cost=cost("verify"), cost_note="LLM calls count successful calls only (187 of 188 in the held-out run); token figures also include the 22 cut-off attempts. Successful calls alone: ≈3,828 prompt + 2,039 completion tokens per question (5.2 attempts per question).",
     time_median_s=med("verify"), example="draft_verify")

node(id="resolve", lane="runtime", kind="code", title="9b · Resolve verdicts", short="keep / revise / fallback / drop",
     summary="Deterministic rules decide what happens to each sentence given the verdict, the rewrite and a sentence-level number check against the cited excerpts.",
     inputs=["draft sentences + verdicts"], outputs=["final sentences with verify_action ∈ keep, keep_name, revise, card_fallback; dropped: drop, number_drop"],
     rules=["Same-paper number repair (v2.1e), for every draft sentence before any verdict logic: a number counts as missing if it is absent from the full cited excerpt blocks (evidence + context units and the 'Paper: title (...)' line; ignore-list numbers never count). The other units of the cited papers are scanned card by card in packet order and units holding a missing number are attached, up to 2 (extra_units, exported verbatim). The extended evidence feeds the number checks, keep_name and revise; the verifier never sees these units.",
            "An unchanged 'rewrite' counts as supported (v2.1e; dropping these cost ≈2.7 points in replay).",
            "keep_name (v2.1c): fires when at least one name (question study names, reduced to their core name since v2.1h — 'ION-2 trial' → 'ION-2' — plus name phrases from the labels of all cards) is in the original but missing from the rewrite, every stripped name is printed in the cited excerpt text, the original passes the sentence number check, and everything the rewrite removed is common or in the excerpts. The original sentence is kept, whatever the verdict.",
            "keep: verdict supported or error, and the sentence's numbers are supported (one small integer ≤ 31 tolerated).",
            "revise: the rewrite differs, does not mention the evidence base (META), adds only words that are common or present in the evidence (compared by word stem) and no new numbers, and its own numbers pass the number check against the evidence (so a rewrite that keeps an unsupported original number is rejected).",
            "Otherwise card_fallback (sentences processed last to first): the best cited card is the one sharing the most numbers with the sentence, ties broken by overlap (share of the card claim's content-word stems found in the sentence). A sentence with numbers needs ≥ 1 shared number; a number-free sentence needs overlap ≥ 0.5. Skipped when every shared number (except 95) is already stated in the final answer; number-free fallbacks are never deduplicated. If no card qualifies: drop (number_drop when the sentence's numbers failed the check).",
            "Known gap: revise never checks whether a question-named study was removed. When keep_name cannot fire (the cited excerpts do not print the name), a rewrite that replaces the name is accepted. This is how held-out W14_EXT_02 collapsed under v2.1e: the excerpts never printed KEYNOTE-189/407 (collective-author bug, step 6b, fixed in v2.1f), the verifier objected to the names, and the accepted rewrites say 'a trial' (81.3 → 0). With identity units restored the gap is still open: in the v2.1h held-out run 5 of 51 accepted rewrites (3 questions) dropped a question-named study (FREEDOM, HORIZON-PFT twice, ADAGIO, RE-COVER). In each case the cited paper's packet never prints the name (FREEDOM, ADAGIO and RE-COVER appear only in its collective author), so no identity unit could name it and the verifier's objection matched the excerpts."],
     code=[span("Pipeline.run", r"        if self.cfg\[\"verify\"\] and draft:", r"        if self.cfg.get\(\"identity_guard\", True\) and final:"), ref("_revision_ok", r"def _revision_ok\("), ref("_number_units", r"def _number_units\("), ref("_same_text", r"def _same_text\(")],
     example="final")

node(id="guard", lane="runtime", kind="code", title="10 · Identity guard + empty fallback", short="drops sentences with unbacked study names; non-empty fallback",
     summary="Drops a sentence that names a question study which none of its cited cards or papers names (label, title, collective author or packet units); guarantees a non-empty answer when usable cards exist.",
     inputs=["final sentences"], outputs=["final sentences (identity_drop removed)"],
     rules=["Identity guard (v2.1a; reworked in v2.1f-h): names = plan entities with named_study = true, ≤ 5 words, containing two consecutive capitals, not in a small stop list, and name-shaped: every word an acronym, a capitalized word, a number or a connector, and not starting with a year ('AC3 knockout mice', '2022 Aldh1l1-CreERT2 study' are descriptions, not names). Each name is reduced to its core (generic wrapper words stripped: 'ION-2 trial' → 'ION-2', 'OPERA trials' → 'OPERA'). A sentence naming one (normalized phrase match, with its all-caps words printed in capitals: 'muscle strength' does not name STRENGTH) is dropped (identity_drop) unless some cited card's reader-written label, the card or packet title, a collective author ('RE-COVER Study Group') or the packet units name it the same way.",
            "Fixed in v2.1f-h (false positives): descriptive planner entities (held-out W12_EXT_13: 'AC3 knockout mice' and 'CNGB1 knockout mice' dropped 4 supported sentences, 100 → 36.4 under v2.1e; dev W14_EXT_16 '2008 CRISPR1 comparison'), generic wrapper words ('ION-2 trial' when the paper prints 'ION-2'; also HORIZON-PFT, EAT, OPERA) and names printed only in a collective author. Replay over the 700 traces recorded before the v2.1h runs: 27 drops with the v2.1e rules, 14 with v2.1g, 6 with v2.1h (the v2.1h runs r1h, r1h2 and held-out v2.1h recorded none); the 6 left are true mismatches (EARLY-AF results attached to the Cryo-FIRST paper; STRENGTH results cited to a review that never names the trial).",
            "Scope: the label is LLM output, and label validation keeps any acronym the question contains, so a reader label that puts the question's trial name on another study's paper passes the guard. The guard only catches names that the writer adds.",
            "Origin: an offline replay of the guard on the v2.0 final34 answer flags the two EARLY-AF sentences (recurrence and safety) that cite the Cryo-FIRST paper (Kuniss 2021). Since r1a the EARLY-AF primary report is retrieved, and no recorded run has this drop.",
            "Empty-answer fallback: if nothing survives, the first card of each of the top 6 key points; with no plan, the first validated card of up to 4 different papers."],
     params=dict(identity_guard=True), code=[ref("_name_shaped", r"def _name_shaped\("), ref("_study_names", r"def _study_names\("), ref("_core_name", r"def _core_name\("), ref("_mentions", r"def _mentions\("), ref("_named_mismatch", r"def _named_mismatch\("), ref("Pipeline.run", r"        if self.cfg.get\(\"identity_guard\", True\) and final:")])

node(id="export", lane="runtime", kind="code", title="11 · Export", short="SPARK submission row, verbatim excerpts",
     summary="Builds the official JSONL row: response with [n] markers and a References list, per-sentence citations, and one reference per cited paper whose excerpt is the title plus the exact units used.",
     inputs=["final sentences, cards, packets"], outputs=["{metadata, response_str, sentences [{sentenceK: {text, supported_citations}}], references [{reference_id, record_id 'PMID: x, PMCID: y', ref_excerpt}]}"],
     rules=["One reference per cited paper, numbered in order of first citation.",
            "ref_excerpt = title + ' ... ' + the units used by the cited cards (evidence + context, incl. the identity unit when one was attached) + the sentence's extra number units + sentence-level identity units, in packet order, joined by ' ... ' — every piece is a verbatim substring of the title, abstract or a whitelisted full-text passage.",
            "Sentence-level identity units (D1, v2.1a): when a sentence names a study (card-label head/acronyms or a named-study entity the card label or title contains) and the excerpt body lacks it, each such name gets one packet unit that prints it (registry/funding line first, then abstract, then shortest), at most 2 per (sentence, card). Component test on the v2.0 final34 answers held fixed (run v2-final34-d1): primary GNF1 unchanged (67.2 → 67.5), strict 27.8 → 36.7.",
            "References section lines: authors (3 + et al), title, journal, year, record id."],
     code=[ref("to_submission", r"def to_submission\("), ref("_identity_units", r"def _identity_units\(")], example="export")

# resources
node(id="qwen", lane="resources", kind="resource", title="Qwen3.5-35B-A3B (FP8)", short="the one LLM for every LLM stage",
     summary="Single open-weight model for plan, read, map, write and verify. Hybrid MoE (≈3B active parameters per token; 30 linear-attention + 10 full-attention layers). Served by SGLang with data parallelism (one replica per GPU).",
     rules=["SGLang 1.0.0, torch 2.14.1+cu130; --dp-size 4 --load-balance-method total_tokens; --context-length 65536; --reasoning-parser qwen3; --constrained-json-disable-any-whitespace.",
            "Memory: the scripts default to --mem-fraction-static 0.85; all v2.1 dev and held-out runs (r1a-r1h, held-out v2.1e-v2.1h) were launched with MEM=0.62 and SERVE_EXTRA='--max-total-tokens 520000' because another user's jobs share the GPUs.",
            "Bottleneck (LLM concurrency): at MEM=0.62 the hybrid model's linear-attention (mamba) state cache is sized from the GPU memory free at launch (5 slots per request), and SGLang caps running requests to fit it: in the held-out run three replicas had 130-142 slots (caps 26-28) and the fourth, on a GPU with less free memory, 55 (cap 11), caps 93 in total; earlier MEM=0.62 runs (up to v2.1g) had 54-56 slots per replica (caps 10-11, ≈42 in total). In the held-out batch up to 75-79 requests queued per replica, the client had 109 requests in flight on average (peak 384 = --max-inflight), and read calls took a median 21 s each (sent → done; v2.1e held-out: 63 s), more than half of it queueing. At MEM=0.85 (final34-cold) the caps were 28-72 per replica. SGLang's own log suggests --mamba-ssm-dtype bfloat16 (halves the state), --max-mamba-cache-size or --mamba-full-memory-ratio.",
            "All calls: temperature 0, JSON schema via response_format (xgrammar), enable_thinking false. At most 3 attempts per call; ×1.6 max_tokens after a length stop.",
            "Per question (held-out 40): ≈38 calls, ≈66K prompt and ≈18K completion tokens."],
     code=["scripts/serve_v2.sh", "scripts/v2_cold_batch.sh", "spark2/llm.py"])
node(id="medcpt", lane="resources", kind="resource", title="MedCPT Cross-Encoder", short="reranker (selection only)",
     summary="ncbi/MedCPT-Cross-Encoder (PubMedBERT-based cross-encoder trained on PubMed search logs), fp16 on the first GPU of the serving set; used only to score candidates in selection.",
     rules=["Bottleneck: one instance is loaded per batch and shared by every in-flight question (40 in the held-out run); Reranker.score holds a lock for a whole scoring pass, so passes from different questions run one at a time on a GPU that also hosts SGLang replica 0. Roughly 2K (query, title+abstract) pairs per question."],
     code=["spark2/search.py:Reranker (l.141)", "spark2/run.py"])
node(id="indexes", lane="resources", kind="resource", title="Tantivy BM25 indexes", short="PubMed 39.2M · PMC 22.5M passages",
     summary="PubMed article-level index (39,166,107 records with title or abstract; fields title^2, abstract, mesh^1.5) and PMC full-text passage index (530,933 whitelisted articles, 22,461,841 passages: abstract/body paragraphs, table text, figure captions). English stemming.",
     rules=["Corpus: official PubMed SPARK snapshot (1,306 shards, dated 2026-08-31, md5-verified) and Challenge_PMCIDs.txt whitelist (532,184 ids; 530,933 retrievable from the PMC Cloud Service)."],
     code=["medharness/index.py", "data/index/pubmed", "data/index/pmc"])

# offline evaluation
node(id="judge_u", lane="offline", kind="eval", title="Judge U (target-blind)", short="claim inventory, no gold",
     summary="Offline only (not part of the submission). A Claude sub-agent reads only the question and the answer sentences and lists atomic claims with duplicates marked. It is told never to open the gold packets (they sit in the same run directory; blindness rests on that instruction, there is no file-access restriction).",
     rules=["Two independent readers per answer.",
            "Splitting: one proposition with its own scope; do not split arms, CI, composite outcomes, disjunctions or coordinated lists sharing one predicate; split endpoints, studies, subgroups, time points, mechanisms, analysis sets, effect measures, and a finding vs its interpretation.",
            "What is scored: background, definitional, recommendation and synthesis statements are claims (they must be correct and supported); explicit conflict/uncertainty statements are claims of that kind; contentless transitions and generic hedges ('more research is needed') go to a separate nonclaims list that is never scored. v2.1e held-out judging: 603 claims over both readers (303 + 300), 581 after duplicates, about 7 scored claims per answer per reader.",
            "Cross-sentence references are resolved from the answer text only; no comparator, time point, endpoint or population may be imported from the question."],
     code=["spark2/judge_workflow.js (judge3)", "spark2/evalpack.py build"])
node(id="judge_me", lane="offline", kind="eval", title="Judge M+E", short="match to gold + excerpt support",
     summary="A second Claude sub-agent matches each claim to the reference nuggets (primary and strict correctness), checks support by the cited excerpts at three levels — primary (identity may come from record/title), excerpt (identity printed in excerpt text, title counts), strict (identity in excerpt body) — and judges every reference nugget.",
     rules=["Per nugget the judge gives a status (full / partial / absent / contradicted), the smallest groups of claims that fully convey it, and nugget-level supported / supported_excerpt / supported_strict flags (true if some full group has every claim supported at that level); it also marks whether each reference conflict was identified and lists spurious conflict claims.",
            "'Correct' = primary_correct: the claim equals, is a component of, or is a superset of a reference nugget or reference-answer statement. A true, supported claim the reference does not contain is off_reference and counts as not correct (v2.1e held-out judging: 94 of 581 root claims), so extra findings lower GNP; extra details on a matched result do not.",
            "Scores (code, not the judge): GNP = root claims (not marked duplicate by stage U; 22 of 603 claims over both readers in the v2.1e held-out judging) that are primary_correct and supported_primary / root claims; GNR = nuggets with status full and the judge's supported flag / nuggets. Excerpt variant: primary_correct + supported_excerpt. Strict variant: strict_correct (the reference entails the whole claim, every number and qualifier) + supported_strict, so strict also tightens correctness: in the v2.1e held-out judging strict GNF1 48.6 would be 53.7 with primary correctness.",
            "GNF1 is macro over questions and the two-reader mean is reported. scripts/v2_compare.py bootstraps only the per-question primary GNF1 difference (10,000 resamples, seed 0, 95% percentile CI, wins/losses at ±2 points); GNP, GNR, excerpt and strict GNF1 and strata are plain macro means without intervals."],
     code=["spark2/judge_workflow.js", "spark2/evalpack.py aggregate2", "scripts/v2_compare.py"])

edges = [("question", "plan"), ("plan", "retrieve"), ("plan", "named"), ("retrieve", "named"), ("retrieve", "rerank"), ("named", "rerank"), ("rerank", "select"),
         ("select", "packet"), ("packet", "read"), ("read", "cards"), ("cards", "map"), ("map", "followup"), ("followup", "map"),
         ("map", "write"), ("write", "verify"), ("verify", "resolve"), ("resolve", "guard"), ("guard", "export"),
         ("export", "judge_u"), ("judge_u", "judge_me")]

spec = dict(commit=commit, pipeline_commit="485eaa8b", version="v2.1h", generated_from=str(RUN), example_from=str(EX), questions_in_stats=nq,
            totals=dict(calls_per_q=round(summ["usage"]["calls"] / nq, 1), prompt_tok_per_q=round(summ["usage"]["prompt_tokens"] / nq),
                        completion_tok_per_q=round(summ["usage"]["completion_tokens"] / nq)),
            timing=json.load(open(RUN / "cold_batch.json")),
            cfg=cfg_defaults, nodes=nodes, edges=edges, examples=examples,
            prompts={k: getattr(P, k) for k in ("PLAN_SYSTEM", "READ_SYSTEM", "MAP_SYSTEM", "WRITE_SYSTEM", "VERIFY_SYSTEM")},
            schemas={k: getattr(P, k) for k in ("PLAN_SCHEMA", "READ_SCHEMA", "MAP_SCHEMA", "WRITE_SCHEMA", "VERIFY_SCHEMA")},
            designs=P.DESIGNS, qtypes=P.QTYPES)
out = ROOT / "docs/v2/diagram/pipeline_spec.json"
out.write_text(json.dumps(spec, indent=1, ensure_ascii=False))
print("wrote", out, len(nodes), "nodes")
