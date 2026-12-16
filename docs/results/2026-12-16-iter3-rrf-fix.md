# Iteration 3 (2026-12-16): RRF fusion fix

**Proxy scores on n=6 with a lenient judge (see Caveats).** The retrieval rows are exact; the end-to-end
rows are noisy.

## Bug

The fused ranking demoted articles found by full-text search or by acquisition actions, in two ways:

1. **Full-text hits were ranked behind the abstract list.** For each query, the PMC passage hits
   (deduplicated to articles) were appended after the up-to-50 PubMed hits and ranked as one list, so
   the best full-text hit scored 1/(60+51) instead of 1/(60+1): every full-text rank was pushed back
   by about 50.
2. **Acquisition rounds were out-voted.** All retrieval rounds accumulated into one global score. The
   initial round sums about 6 queries x 2 indexes, while a SEARCH_FACET or SEARCH_COUNTER action adds
   one query, so the articles an action was run to find could not beat the initial top-30. Replaying
   the 6 search actions of `s1-q35-iter2` offline: of each action's own top-8 articles, only 0-2 newly
   entered the candidate pool.

A related selection limit (not fusion): an article read in full by READ_FULLTEXT kept its
3-sentence cap, so its newly read passages could only displace its existing sentences.

## Fix

- `pipeline.rrf()`: each (query, index) ranking contributes `w / (k + rank)`, with the rank counted
  inside that ranking; per-index weights in `retrieval.channel_weights` (default 1.0 each).
- Fused scores are stored per retrieval round (`doc["rounds"]`). `pipeline.candidate_pool()` takes the
  initial round's top `retrieval.docs` (30) plus each later round's top `retrieval.docs_per_round` (8).
  The select prior is an article's best score relative to the top score of the same round.
- `select.read_extra` (3): extra sentences allowed from an article that an action read in full.
- `tests/test_fusion.py`. New `medharness recall RUN` (where gold articles are lost, and whether actions
  put new evidence in front of the writer; writes `recall.md`). `score.md` now reports gold PMIDs
  retrieved/top30/evidence/cited.

## Results (Qwen3.5-35B-A3B writer, 6 demo questions)

Initial-round rank of the example (gold) articles, same plan queries, BM25 only:

| q | PMID | before | after |
|---|---|---|---|
| PMT2_1 | 29259203 | 16 | 6 |
| PMT2_1 | 34248972 | 245 | 130 |
| PMT2_2 | 34293069 | 9 | 7 |
| PMT2_5 | 40796244 (ASPREE) | 32 | 10 |
| PMT2_6 | 41066010 | 13 | 18 |

31393946 stays at rank 2. The two PMT2_3 articles, the two PMT2_4 atlases and PMT2_6's 41379766 are
outside the top 1000 either way; 35544666 is not in the corpus. Gold articles in the initial top-30:
4/11 before, 5/11 after.

| run | GNP | GNR | GNF1 | gold articles in writer evidence / cited | tokens/q |
|---|---|---|---|---|---|
| S0 before (`s0-q35-iter2`) | .422 | .591 | .455 | 3 / 2 | 2.8k |
| S0 after (`s0-q35-iter3`) | .516 | .588 | .505 | 4 / 3 | 2.9k |
| S1 before (`s1-q35-iter2`) | .390 | .445 | .408 | 2 / 2 | 7.5k |
| S1 after (`s1-q35-iter3`) | .339 | .606 | .384 | 4 / 3 | 7.9k |

S1's 12 actions: 10 changed the writer's evidence in both runs; new evidence was cited in the next
answer for 6 of 12 before and 8 of 12 after (`runs/s1-q35-iter*/recall.md`).

## Caveats

- **The judge is too lenient.** In `s0-q35-iter2` PMT2_5, at least 5 of the 7 nuggets counted as covered
  were matched by generic claims that lack the nugget's numbers or trial (for example, "meta-analyses
  have failed to demonstrate a net clinical benefit" counted as "the USPSTF review included 13
  trials"). The PMT2_5 GNF1 drop (.70 to .50) is mostly this, and T2QS deltas are dominated by single
  CCA flips. Judge v2 is the first item of the Phase 1 plan
  ([`docs/plan/2026-12-16-phase1-harness-rsi.md`](../plan/2026-12-16-phase1-harness-rsi.md)).
- **S1 is still below S0.** Actions now bring evidence that gets cited, but each round rewrites the
  answer from scratch and adds claims the gold does not contain (GNP down). Next: preserve supported
  sentences, revise incrementally, and choose actions by expected value.
