export const meta = {
  name: 'spark-v2-judge3',
  description: 'Two-reader grounded nugget evaluation (target-blind inventory, then matching+support) of SPARK v2 answers',
  phases: [{ title: 'Inventory', detail: 'target-blind claim decomposition' }, { title: 'Match+Support', detail: 'reference matching and excerpt support' }],
}

// args: { jobs: [{ tag, run_dir, qids: [...] }], readers: 2, reuse_u: false }. Packets come from `python -m spark2.evalpack build`.
// reuse_u: skip stage U and read the inventory from <run_dir>/eval/u_inv/<qid>.r<N>.json (answer sentences unchanged).
// Collect with `python -m spark2.judge_collect --journal <journal.jsonl> --run <run_dir> --tag <tag> [--u-dir ...]`, then `evalpack aggregate2`.
const READERS = args.readers || 2
const REUSE_U = !!args.reuse_u

const U_SCHEMA = {
  type: 'object',
  properties: {
    claims: { type: 'array', items: { type: 'object', properties: {
      id: { type: 'string' }, sentences: { type: 'array', items: { type: 'integer' } },
      text: { type: 'string', description: 'standalone proposition with its own scope; anaphora resolved from answer text only' },
      kind: { type: 'string', enum: ['finding', 'background', 'synthesis', 'conflict', 'uncertainty', 'other'] },
      duplicate_of: { type: 'string', description: 'root claim id if this is a semantic repeat with identical scope, else empty' } },
      required: ['id', 'sentences', 'text', 'kind', 'duplicate_of'] } },
    nonclaims: { type: 'array', items: { type: 'object', properties: { sentence: { type: 'integer' }, text: { type: 'string' } }, required: ['sentence', 'text'] } },
  },
  required: ['claims', 'nonclaims'],
}

const V_SCHEMA = {
  type: 'object',
  properties: {
    claims: { type: 'array', items: { type: 'object', properties: {
      id: { type: 'string' }, matched: { type: 'array', items: { type: 'string' } },
      primary_correct: { type: 'boolean' }, strict_correct: { type: 'boolean' }, off_reference: { type: 'boolean' }, contradicts: { type: 'boolean' },
      supported_primary: { type: 'boolean' }, supported_excerpt: { type: 'boolean' }, supported_strict: { type: 'boolean' }, note: { type: 'string' } },
      required: ['id', 'matched', 'primary_correct', 'strict_correct', 'off_reference', 'contradicts', 'supported_primary', 'supported_excerpt', 'supported_strict', 'note'] } },
    nuggets: { type: 'array', items: { type: 'object', properties: {
      id: { type: 'string' }, status: { type: 'string', enum: ['full', 'partial', 'absent', 'contradicted'] },
      groups: { type: 'array', items: { type: 'array', items: { type: 'string' } } },
      supported: { type: 'boolean' }, supported_excerpt: { type: 'boolean' }, supported_strict: { type: 'boolean' }, missing: { type: 'string' } },
      required: ['id', 'status', 'groups', 'supported', 'supported_excerpt', 'supported_strict', 'missing'] } },
    conflicts: { type: 'array', items: { type: 'object', properties: {
      index: { type: 'integer' }, identified: { type: 'boolean' }, event_claims: { type: 'array', items: { type: 'string' } } },
      required: ['index', 'identified', 'event_claims'] } },
    spurious_conflict_claims: { type: 'array', items: { type: 'string' } },
    summary: { type: 'string' },
  },
  required: ['claims', 'nuggets', 'conflicts', 'spurious_conflict_claims', 'summary'],
}

const U_RUBRIC = `Rubric for claims (nuggets). Official definition: a nugget is "a distinct, atomic, independently assessable piece of information that directly contributes to answering the question ... a single meaningful proposition".
- A claim is one independently true/false proposition together with its own scope and payload: study, population, intervention, comparator, endpoint, timepoint, analysis set, direction, estimate, CI/p-value.
- Do NOT split: the two arms of one comparison, an estimate from its CI or p-value, a composite outcome, a disjunction, or a coordinated list that shares one predicate.
- DO split: different endpoints, studies, subgroups, timepoints, analysis sets, effect measures (arm-level rates vs relative effect stated as separate assertions), mechanisms, and a finding vs its interpretation.
- Background, definitional, recommendation and synthesis statements are claims. Contentless transitions or generic hedges ("more research is needed") are nonclaims: list them under nonclaims.
- A semantic repeat with identical scope gets duplicate_of = the root claim id (the root keeps duplicate_of = "").
- An explicit statement of conflict, mixed evidence or uncertainty is a claim with kind conflict/uncertainty.
- Read the answer as one coherent paragraph: resolve explicit cross-sentence references ("the trial", "both drugs") from the answer text only; record all sentence indices a claim draws on. Never import a comparator, time point, endpoint or population from the question.`

const U_PROMPT = (RUN, qid) => `You are stage U (target-blind claim inventory) of an evaluation of a biomedical evidence-synthesis answer.
Read ONLY this file: ${RUN}/eval/packets_u/${qid}.json (the question and the numbered answer sentences). Do not open any other file in that directory tree (in particular never open ${RUN}/eval/packets/ or traces): you must be blind to the reference answer and to the evidence.
${U_RUBRIC}
Give each claim an id c1, c2, ... in answer order. Return the inventory.`

const V_PROMPT = (RUN, qid, inv) => `You are stage M+E (reference matching and evidence support) of a Grounded Nugget Precision/Recall evaluation for the NIH SPARK PubMed/PMC Task 2 (official metric: GNP = answer nuggets that are correct, i.e. present in the reference response, AND supported by the provided evidence / all answer nuggets; GNR = reference nuggets correctly covered with supporting evidence / all reference nuggets).

Read the packet: ${RUN}/eval/packets/${qid}.json . It has: question; reference_nuggets (gold; key_elements explain what each needs; source_span shows its source sentence); reference_conflicts; reference_answer (official prose answer, may be empty); answer_sentences (index, text, citation numbers); references (citation number -> record_id and excerpt; the FIRST piece of each excerpt, before the first " ... ", is the paper title).

The target-blind claim inventory from stage U (do not re-split; judge exactly these claims):
${inv}

For EVERY claim (including duplicates) decide:
- matched: reference nugget ids whose proposition this claim expresses (possibly partially).
- primary_correct: the claim's core proposition equals, is a proper component of, or is a superset of a reference nugget (or of a statement in reference_answer), and none of its extra qualifiers contradict the reference. Extra true details of the same result (population, setting, sample size, p-value, design) do not make it incorrect.
- strict_correct: the reference (nuggets or reference_answer) entails the ENTIRE claim, every number and qualifier included.
- off_reference: the claim states a fact that is not in the reference at all (then primary_correct=false).
- contradicts: it contradicts the reference (wrong number, direction, arm, outcome, time window or study binding).
- supported_primary: the excerpts of the references cited by the claim's sentence(s) (only those citation numbers) state or directly entail every element of the claim. The title piece and record_id may establish which study/trial a paper is, but never results, periods or populations. Derived statistics not reported in the excerpts are unsupported. Association is not causation.
- supported_excerpt: same as supported_primary, but study identity (trial name, acronym or author-year label) must be stated somewhere in the cited excerpt text; the title piece counts, the record_id alone does not.
- supported_strict: same, but study identity must also be supported by excerpt text other than the title piece.
- note: one short phrase on any problem.
For EVERY reference nugget decide:
- status: full = the answer's claims (one or several jointly, linked explicitly to the same study/setting) express its proposition with all required elements correctly bound; partial = some elements present but not all; absent; contradicted.
- groups: minimal sets of claim ids that fully convey it (empty unless full).
- supported: some full group in which every claim is supported_primary. supported_excerpt: same with supported_excerpt. supported_strict: same with supported_strict.
- missing: what is missing or wrong (short; "" if full).
Matching rules: equivalent wording, rounding to the reported precision and unit conversion are fine. NOT equivalent: risk vs odds, PPV vs sensitivity, pooled vs per-period, a weaker bound for an exact value, nonsignificant vs "no effect", noninferior vs superior. Study identity is required only when the nugget is study-specific. The question can resolve references but never supplies a missing condition, and a single nugget need not answer the whole question.
Conflicts: for each reference_conflicts item (by 0-based index), identified = some claim explicitly states that disagreement/uncertainty with both sides and correct scope (juxtaposed numbers alone do not count); event_claims = those claim ids. spurious_conflict_claims = claims asserting a conflict/controversy that the reference does not contain.
Be strict on numbers, arms, outcomes, time windows and study bindings; lenient on wording. summary: 1-2 sentences on the main errors.`

const items = []
for (const job of args.jobs) for (const q of job.qids) for (let r = 1; r <= READERS; r++) items.push({ tag: job.tag, run: job.run_dir, qid: q, reader: r })

const results = await pipeline(items,
  (it) => REUSE_U
    ? Promise.resolve({ file: `${it.run}/eval/u_inv/${it.qid}.r${it.reader}.json` })
    : agent(U_PROMPT(it.run, it.qid), { label: `U:${it.tag}:${it.qid}:r${it.reader}`, phase: 'Inventory', schema: U_SCHEMA }),
  (u, it) => u && agent(V_PROMPT(it.run, it.qid, u.file
      ? `(read it from this file: ${u.file} ; it is JSON with claims [{id, sentences, text, kind, duplicate_of}])`
      : JSON.stringify(u)),
    { label: `ME:${it.tag}:${it.qid}:r${it.reader}`, phase: 'Match+Support', schema: V_SCHEMA })
    .then(v => ({ tag: it.tag, qid: it.qid, reader: it.reader, ok: !!v }), e => ({ tag: it.tag, qid: it.qid, reader: it.reader, error: String(e) })),
)
return results.filter(Boolean)
