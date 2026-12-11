# SPARK PubMed/PMC Task 2: rules digest, verified data facts, open questions

Sources (read 2026-12-11): the NIH announcement page, the portal page (Challenge Management
Platform, challenge 199) and *PM-PMC-Task2-Description-and-Evaluation.pdf*, all supplied as PDFs
because both sites are unreachable from our devserver. Not yet seen: the portal's *Challenge FAQ*
and *Submission Timeline* documents.

## Task

Input: an information need (`info_need_id`, `info_need`), up to ~1,000 of them. Output: one
UTF-8 JSONL record per question with four top-level keys:

```
metadata: {team_id, submission_id, info_need_id, info_need}
response_str: the answer with inline [n] markers on every answer sentence + a References section
              with valid PMIDs/PMCIDs
sentences: [{"sentenceK": {"text": <sentence without markers>, "supported_citations": ["n", ...]}}]
references: [{"reference_id", "citation": <PMID or PMCID>, "ref_excerpt": <supporting passage>}]
```

The guideline calls the identifier field `citation`, but the official sample file uses
`record_id` ("PMID: x, PMCID: y."). We emit whichever `export.citation_field` names (default
`record_id`, matching the sample) until the organizers confirm.

The ideal response is "highly objective and concise, synthesizing all essential facts without
extraneous background filler", and it "must explicitly highlight areas of scientific uncertainty,
mixed evidence, or competing hypotheses, if applicable".

A **nugget** is "a distinct, atomic, independently assessable piece of information that directly
contributes to answering a question ... a single meaningful proposition". The official examples
are "Mutations in BTK were associated with clonal expansion in patients with relapsing CLL" and
"The clonal expansion associated with PLCG2 mutations suggests acquisition of ibrutinib treatment
resistance".

## Scoring

- **Phase 1** (200 questions) selects the top N systems. **Primary metric: Grounded Nugget F1.**
  - GNP = nuggets in the response that are correct (present in the reference response) and
    supported by the provided evidence / all nuggets in the response.
  - GNR = reference nuggets correctly covered with supporting evidence / all reference nuggets.
- **CCA** (Conflict / Controversy) is folded in by a weighted sum. It is a P/R/F1 over identified
  conflicts: precision = correct conflicts / conflicts the system identified; recall = correct
  conflicts / conflicts in the reference set.
- **T2QS = w·GNF1 + (1−w)·CCA**, with w in [0, 1] **not disclosed**. The portal shows a single
  "100 points" algorithmic criterion. References are "expert-verified reference sets of relevant
  documents and evidence".
- **Phase 2** (private questions, the system running as Docker on NIH AWS): T2QS is the primary
  ranking metric. Ties are broken by ease of use, compute time, compute effort and memory footprint.

Implications for the harness: every sentence needs excerpts that support all of its content, and
uncited or unsupported content costs precision. Facts the question does not need also cost
precision. Conflicts must be stated explicitly where they exist, without false alarms elsewhere.
Cost and latency matter only in Phase 2 and only as tie-breakers.

## Timeline

| Milestone | Date (ET) | Source |
|---|---|---|
| Registration opened | 2026-09-15 | NIH, portal |
| **Registration closes** | **2027-01-01 23:59** (portal) vs 2027-01-15 (NIH page) | conflict: plan for Jan 1 |
| Docker image + system description + docs ("code upload close") | 2027-01-15 | NIH, guideline |
| Evaluation questions released / submissions open | 2027-01-18 | NIH, guideline |
| Answer submissions close (portal upload) | 2027-01-31 23:59 | NIH, portal |
| Judging | 2027-02-01 to 2027-03-29 | NIH |
| Winners announced | 2027-03-30 | NIH, portal |

Up to **3 submissions per task**. Using multiple accounts to get around the limit disqualifies the participant.

## System and resource rules

- Only publicly available open-weight LLMs, open-source software and public resources may be used.
  No proprietary hosted models, and no restricted-access software, models or datasets at run
  time. Every model must be inside the submitted Docker image(s).
- Execution is fully isolated with zero egress, except approved NLM-hosted services such as
  **UMLS UTS** and challenge-specific endpoints, to be listed later. UTS could support synonym
  expansion at run time.
- Every artifact (software, models, indexes, data, docs) must have been created or last modified
  on or before **2027-01-15**. Cryptographic hashes may be requested, and later artifacts must
  match them. Run manifests and corpus SHA-256s are kept for this reason.
- The January 15 deliverable is a system description, architecture, deployment and execution
  instructions, and CPU/memory/GPU/storage estimates. A GitHub/Docker repository link is
  accepted. Images, code and large artifacts are requested later. Single-container and
  multi-container or distributed designs are both allowed.
- Prizes: Task 2 pays $125k in total, $100k for first place and $25k for second. A monetary
  prize requires the individual or team lead to be a US citizen or permanent resident. Federal
  and HHS employees are excluded. Participants warrant that they own or have the right to use
  their submission and grant NIH a non-exclusive license.

## Corpus (verified here)

| Item | Fact |
|---|---|
| PubMed definition | official: publication date 1959-01-01 to 2026-07-31, preprints (D000076942) excluded |
| PubMed snapshot | `ftp.ncbi.nlm.nih.gov/pubmed/.pubmed-spark/`: 1,306 shards `pubmed27n0001..1306.xml.gz`, dated 2026-08-31, 53.7 GB; all md5-verified, SHA-256s in `data/raw/pubmed/manifest.jsonl` |
| PubMed records | 39,167,524 records parsed; 0 preprints; 10,127,995 without abstracts; 34,289 retracted (excluded from retrieval); 105 carry 2027 issue dates (kept, since they are in the official snapshot); 39,166,107 indexed (unique PMID with a title or abstract) |
| PMC definition | `Challenge_PMCIDs.txt` (532,184 PMCIDs): CC license, NIH funding/intramural, date and status criteria. Official access paths include the PMC Cloud Service (AWS), OAI-PMH, BioC, E-utilities and the ID Converter |
| PMC download | PMC Cloud Service (`pmc-oa-opendata`), S3 inventory 2026-12-10; XML md5 checked against the metadata JSON. 532,132 retrieved; 52 not in the AWS dataset; 20,945 multi-version (latest taken, all recorded); 13 retracted |
| PMC licenses | CC BY 413,154 · CC BY-NC 57,453 · CC0 30,410 · CC BY-NC-SA 27,859 · TDM 2,509 · other/none 799 |
| PMC passages | 22,517,875 (abstract paragraphs, body paragraphs, table text, figure captions) |
| ID crosswalk | `ftp.ncbi.nlm.nih.gov/pub/pmc/PMC-ids.csv.gz` (downloaded, not yet used) |

Demo references: 11 of the 12 example PMIDs are in the snapshot. 11 have PMCIDs and 9 of those are
whitelisted. **PMT2_6's references PMC12511246 and PMC13017459 are not on the whitelist**, so
only their abstracts are eligible. **PMT2_5's USPSTF evidence report (PMID 35544666) is not in the
snapshot at all**: no shard contains it (it is a Bookshelf report, and the snapshot has 0
`PubmedBookArticle` records), even though the demo answer cites it and the guideline requires
corpus-only citations.

## Demo file facts (`medharness audit`)

6 questions, 23 sentence entries, 12 references. Every `ref_excerpt` is a placeholder. 6
sentences have no citation; PMT2_4 even splits "Guo et al." into its own sentence.

## Decisions taken in v1

- One reference per cited article. Its `ref_excerpt` is the cited source sentences joined by
  ` ... `, each a verbatim substring of the title, abstract or a whitelisted full-text passage.
- The citation value is `PMID: x, PMCID: y` (or whichever exists).
- Sentences without a valid citation are dropped, not emitted uncited.
- Full text is used only for whitelisted PMCIDs. Abstracts are used for every PubMed record.
  Retracted publications are excluded.

## Open questions (FAQ, Jan 7 information session, organizers)

1. Value of w, the nugget matching procedure, and how CCA treats questions without conflicts
   (an empty reference and empty output give 0/0).
2. `citation` vs `record_id`, and the value format (`PMID: x`, `PMC…`, or both).
3. Several excerpts from one article: one reference or several? Maximum excerpt length?
4. Are table text and figure captions acceptable excerpt sources?
5. Which PMC version counts for multi-version articles?
6. Is there a validation set beyond the 6 demos, and can it be used for training?
7. AWS instance types, GPU, memory, disk and wall-clock limits; the list of allowed endpoints;
   how multiple runs are registered.
8. May review articles that directly answer a question be cited? (We assume yes.)
9. The PMT2_5 demo cites PMID 35544666, which is outside the corpus. Are NCBI Bookshelf
   records citable, and will reference answers be restricted to the snapshot?
