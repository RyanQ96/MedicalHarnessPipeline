# Multi-report witnesses in P1

**Decision on 24554** — One of three settled inputs exposes a binding that the prior syntax could not express. A single authorized A3 diagnostic could test whether the Writer uses it. No model was run. There is no evidence yet of better prose, scientific validity or scores. Do not promote.

## Intervention

The base is `d38f0e981496f1117f718b63b92f56e47e022830`. The only experimental change is an additional first-draft sentence form. The production `Harness.run → full_writer.deliver` path accepts this optional configuration.

```toml
[full_writer]
enabled = true
order = "uses_first"
revision = "preserve_explicit"
relation_witnesses = true
```

Omitting the switch or setting it to false preserves the default. The branch rejects mixed use with inline, outcome map/direct, menu, rebind, reminder, a shared write or other orders/revisions before any call. If fewer than three eligible reports can coexist, even the enabled arm issues the original P1 request. No new evidence goes to the model. The only extra user field on an active request is the list of allowed card and result alias pairs.

* Ordinary sentences still take one or two cards. A report explicitly analyzing pooled data can support its reported pooled estimate by itself. It cannot establish agreement in every trial from that estimate alone.
* For one measured outcome across three or more studies, the Writer may give ordered `witnesses`, a single `outcome` and `text`. Each witness points into one projected single-report card. Existing pre-pool study maps nominate non-title result addresses, excluding explicit context edges and publication types already excluded by `primary._EXCLUDE`. The original card and all its attached lines stay intact. No line is borrowed from a neighboring card.
* Require one source-locatable registration per report **in the existing mapper's NCT/ISRCTN namespace and window**. No new parsing of titles or clinical terms is used to decide a claim. Multiple maps, conflicting mapped codes and duplicate paper, DOI, PMCID, mapped study name or registration across sides cannot establish three witnesses. Different codes do not prove different cohorts. A code may be mentioned incidentally. One study can have multiple registrations and an extension may get another code. Hidden overlap still requires semantic rejection. This restriction misses studies without mapped codes.
* Only the selected card paths are expanded, in selection order with stable de-duplication. The audit retains the position, label, exact side addresses, registration provenance and original aliases. Registration-only lines never enter citations through this mechanism. The label is draft metadata. Completion may reword the claim. It sees the same ordered excerpts as for any P1 row. Local checks the actual revised wording with that row's evidence. Whole sees the actual retained combination. Static checks, the local and global protocols, caps, export and fallback are unchanged. A fallback can still contain a faulty upstream claim.

## Reproduce without services

Run from the isolated worktree with the existing CPU tokenizer and libraries.

```bash
export CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export PYTHONPATH="$PWD:$PWD/tests"
PY="$HOME/MedicalHarness/.venv/bin/python"
"$PY" -B -m unittest -q tests.test_relation_witnesses tests.test_outcome_writer tests.test_preserve_revision tests.test_writer_completion tests.test_writer_delivery tests.test_evidence_menu tests.test_evidence_rebind
"$PY" -B -m scripts.replay_relation_witnesses --grammar
```

86 tests passed including 15 new tests. The CPU validator and XGrammar 0.2.7 compiler from the SGLang 1.0.0 environment accepted all three control and all three switch settings. A synthetic grammar matcher accepted ordinary, relation and mixed sequences and rejected a bare three-card ordinary row. The schema uses object alternatives with bounded arrays and enums. Uniqueness and cross-report collisions are checked in Python after decoding. Neither a real decode nor downstream context fit is established by grammar compilation.

The script checks the A1 proof-b trace and the guarded replay locks, then replaces the old tail at scope pick. A2/A3 require their own settled locks and trace digests. `checkpoints()` yields the minimal Writer state and the four historical request hashes separately. State contains the original answer and evidence from the Writer entry, document and span tables, and the study maps with a scope-pool boundary. No terminal answer, proposal from the previous Writer or downstream vote is used to generate a request. `capture` interrupts the actual delivery callback before transmission. Only the first request is regenerated and compared against its historical hash. Subsequent hashes are historical identifiers only. Real inputs never receive synthetic answers.

| Input | Cards / excerpts | All reports | Eligible triples without registry | With registry | First prompt tokens off → on |
| --- | ---: | ---: | ---: | ---: | ---: |
| A1 guarded | 4 / 10 | 3 | 1 | 0 | 1981 → 1981 |
| A2 | 8 / 21 | 5 | 0 | 0 | 3816 → 3816 |
| A3 | 10 / 12 | 3 | 1 | 1 | 2743 → 2993 |

The no-registry column only removes that structural requirement offline. It keeps all other restrictions. A1 would admit a triple including an original report and follow-up. A2 still excludes a protocol, a pooled analysis and a result also marked as context from the additional syntax. U6/U7 for 36030328 remain ordinary options for the directly reported pooled finding. No change is proposed to causal language.

A3 has 12 card-line addresses, five distinct lines and 60 unordered choices of one address per report, collapsing to four sets of actual result lines. For example, U1/S5, U4/S1 and U6/S9 address 30480729#a11, 33098856#a6 and 33247955#a7. This is an illustration of the available paths, never a prescribed model answer. U9/S10 refers to enrollment counts and cannot establish the treatment effect. The registration line 30480729#a17 is absent from the projected cards. That line also names EudraCT, and 33247955#a2 names UMIN. Only the mapped namespace is checked. No extra registration identity may be inferred in prose.

## Limited handoff

The unchanged A1 and A2 inputs are structural controls. Reuse their signed baseline status without claiming fresh inference. Only A3 changes, from `219d337312744c94b21c4c1bed6f9605b5bdef53785ff8e6e0672587d886d10f` to `0ba5e80d0abcb0d7ad653e5dd01ca38e2ac2e3f052b4d12483e75623ca345679`. After separate authorization, a supervised backend can take the changed checkpoint, verify the first hash via `capture(state, relation_witnesses=True)`, call `full_writer.deliver` once with the above configuration and that backend, then use `export.render` on the returned state in place. Never supply a historical model vote. Reserve at most 2,048 + 2,048 + 3,072 + 3,072 = 10,240 output tokens for write, complete, local and whole, one call each. Check the 32,768 context budget per actual request. No service or dispatch path is included in this replay.

Inspect first-draft witnesses, revised wording, admitted positions, article links and merged reference excerpts separately. A one-card claim like U8 can still enter through ordinary syntax. The synthetic suite shows that two permissive judgments can deliver this error or a discordant, unrelated or overlapping side despite a structurally valid triple. Check for those failures, missing retained quantitative details, invalid selections, fallback and unnecessary citations. A successful narrow reformulation should be distinguished from a successful multi-report binding. One active case can falsify the proposed mechanism but cannot qualify it for general use.
