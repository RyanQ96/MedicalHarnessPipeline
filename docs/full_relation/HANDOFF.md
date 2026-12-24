# Independent check and adapter handoff

The source and regression pin is b1156da6f065ed7dd16bcc6d06797776ce9a9594. The parent design is b7815a5f6e617e702a11960fd79ea5989b49ae02 on 6d9774ebdaf24347eefc82c35b791f2218102350. The only existing production file changed is medharness/pipeline.py, immediately after full_writer.deliver. The new config inherits full_quality_1224.toml with only full_writer.relation_recovery=true added. The baseline name is inherited, so an independent controller must allocate an exclusive output directory.

## Read-only reachability

Use a complete pre-suffix State from the pinned Writer. Supply the full ordered event history ending at full_writer, original docs and spans, without truncating the delivery. The caller must establish source/config identity and validate its own external manifest. The function cannot attest to the lineage of arbitrary input files.

~~~python
from dataclasses import fields
from medharness.pipeline import State
from medharness.full_relation import eligibility

state = State(**{f.name: trace[f.name] for f in fields(State)})
gate = eligibility(state)
~~~

This makes zero calls and has no side effects. It does not inspect semantic votes. It needs the contrast proposal's left and right IDs, kind and original text to check the joined scope_merge entry. No proposal text or old verdict is passed as evidence. Old report_check or study_check result_ids for the exact original card can narrow a result nomination irrespective of the old decision. Absent that split, non-title lines are nominees only. Missing necessary definitions are a semantic barrier even if numbers match.

The return has eligible and reason. On success position is the one-based excluded **pre-Writer** position. The sides under left and right carry cid, report, source_ids in original order, result_options and already_cited. Each S token maps back through the original full_writer event's aliases. The result counts possible input routes only. Already expressed, irrelevant or insufficient relations can still qualify structurally. A failure such as no_selected_relation, wrong_completion, no_room, pair_drift, overlapping_reports, ambiguous_roles, stale_source or would_expand_old_reference stops before any proposal. Report missing provenance separately from absence of a comparison.

## Suffix entry

For a future separately authorized controller with a verified completion, the sole entry after the unchanged Writer is shown below. Do not call this on a state already processed by Harness.run with recovery on. Never call append without a controlled backend in offline checks. It otherwise uses the standard local transport. Do not use eligibility as a model permission.

~~~python
from copy import deepcopy
from types import SimpleNamespace
from medharness import cli, export, full_relation

cfg = cli.load_config("configs/full_relation_1224.toml")
trial = deepcopy(state)
audit = full_relation.append(SimpleNamespace(cfg=cfg), trial, backend=controlled_callback)
row = export.render(trial, cfg["team_id"], cfg["submission_id"],
                    cfg["export"]["citation_field"])
~~~

The synchronous callback receives (tag, raw_request_bytes) and returns a dict with finish, prompt, completion and value. The last field is the decoded public JSON object. Check model, raw bytes, duplicate keys, usage and identities in the outer adapter. The engine's exact token count plus reserve must fit 32768 before sending. The library rechecks using reported usage after receipt. The in-memory intent event does not replace a persistent write-ahead ledger. No retries. An ambiguous callback error is a failed attempt and consumes its reservation. An ordinary Exception is turned into failed. A process interruption remains the caller's responsibility.

| Tag and event stage | Wire role | Cap | Inputs |
|---|---|---:|---|
| relation_write | write | 2048 | Question, delivered prose for duplication, selected report excerpts |
| relation_left | local | 3072 | Left clause, proposed result IDs and left excerpts only |
| relation_right | local | 3072 | Right clause, proposed result IDs and right excerpts only |
| relation_local | local | 3072 | Exact new sentence with its final index, both sides and actual excerpts |
| relation_whole | whole | 3072 | Question and exact prospective answer, each sentence with its own excerpts |

The first role uses Qwen thinking off. The others use GPT-OSS low. Every stage is conditional on all prior gates. The maximum suffix is five calls and 14336 reserved output tokens. The original Writer's four calls and 10240 reserve are separate. Upstream costs are additional. Account for physical attempts and usage separately. State.cost counts usage-bearing events only.

A disabled suffix returns None without logging. When enabled, only events grow until success. Each attempt logs request_sha256, reserved, seconds, usage when available, valid and the schema-valid public response if available. Valid describes the envelope and schema, not the verdict or scientific support. The return dictionary is also recorded in the final full_relation event with status, reason, eligibility, attempts, reserved, appended and optional candidate or error. Treat failed separately from skipped, abstained and vetoed. Only appended changes answer and evidence by suffix. The preceding full_writer event, all old sentence bindings, article excerpts and reference numbers are retained. The latest answer, rather than full_writer.admitted alone, feeds export.render.

## Reproduction and limits

~~~sh
sha256sum -c docs/full_relation/SHA256SUMS
PYTHONPATH="$PWD" /home/qiurui96/MedicalHarness/.venv/bin/python -B -m unittest discover -s tests -p 'test_full_*.py' -v
~~~

The inventory tests use scripted replies including invalid receipts. One exercises the real scope selection finish, contrast projection and export. Another checks the first four request bytes with the switch off and on. The counterexample gives two supported observations an unjustified interaction. When the relation check and Whole both miss the inference, it is delivered. These tests establish control flow and failure protection only. They give no real hit rate, token consumption, resource clearance or improvement estimate.
