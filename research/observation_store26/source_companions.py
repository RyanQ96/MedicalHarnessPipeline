"""S36. Project separate, fallible leads at the Scope → W1 boundary."""

from copy import deepcopy
from dataclasses import replace

from medharness import full_writer, scope_synthesis
from medharness._writer_contract import require
from medharness.pipeline import State

from . import scope_records


def _ids(values, name):
    require(type(values) is list and all(type(v) is str and v.strip() for v in values),
            f"invalid {name}")
    unique = set(values)
    require(len(unique) == len(values), f"duplicate {name}")
    return unique


def _validate_rows(state, candidates):
    """Check identity within each collection and re-split each cited report once."""
    cited = {}
    for rows in (candidates.values(), state.answer):
        seen = set()
        for row in rows:
            require(isinstance(row, dict) and row.keys() == {"text", "spans"}
                    and type(row["text"]) is str and row["text"].strip(), "invalid finding")
            path = row["spans"]
            require(_ids(path, "source path"), "empty source path")
            identity = row["text"], tuple(path)
            require(identity not in seen, "ambiguous finding")
            seen.add(identity)
            for sid in path:
                key = state.spans.get(sid, {}).get("key")
                require(type(key) is str and key.strip(), "missing source or report")
                cited.setdefault(key, set()).add(sid)
    for key, ids in cited.items():
        scope_records._validate_sources(state, key, ids)

    # Native Writer indexes these fields directly. A missing field in a
    # defaultdict must not materialize a new value on the fallback state.
    for row in state.answer:
        reports = scope_synthesis.keys(state, row)
        for key in reports:
            doc = state.docs[key]
            require(doc.get("pmid") == key and (len(reports) > 1 or "year" in doc),
                    "invalid Writer document")


def _validate(state, candidates, eligible, selected, retained):
    require(isinstance(state, State) and type(state.question) is str and state.question.strip()
            and type(state.answer) is list and type(state.events) is list
            and isinstance(state.spans, dict) and isinstance(state.docs, dict), "invalid State")
    for event in state.events:
        stage = event.get("stage") if isinstance(event, dict) else None
        require(type(stage) is str and stage.strip() and not stage.startswith("full_writer")
                and stage not in ("scope_pool", "scope_pick", "scope_revision", "scope_appeal",
                                  "contrast", "contrast_veto", "contrast_check", "scope_merge"),
                "expected history before scope_pool")

    require(isinstance(candidates, dict), "invalid candidate mapping")
    _ids(list(candidates), "candidate IDs")
    pool = _ids(eligible, "eligible")
    chosen = _ids(selected, "selected")
    safe = _ids(retained, "retained")
    require(eligible == [cid for cid in candidates if cid in pool], "eligible membership or order")
    require(chosen <= pool, "selection outside eligible pool")
    require(retained == [cid for cid in selected if cid in safe], "retained membership or order")
    held = _ids(state.evidence, "evidence")
    _validate_rows(state, candidates)
    require(all(candidates[cid] in state.answer for cid in retained), "missing retained finding")
    return held


def _bindings(payload, aliases):
    """Resolve physical S labels before comparing findings across projections."""
    return {card["id"]: dict(text=card["text"], spans=[aliases[s] for s in card["source_ids"]])
            for card in payload["cards"]}


def _anchor_results(state, candidates, retained, singles):
    """Index verified result paths once, before considering any additions."""
    results = {}
    for cid in retained:
        row = candidates[cid]
        if row not in singles.values():
            continue
        report, = scope_synthesis.keys(state, row)
        result, _ = scope_records._roles(state.events, row, report)
        if result:
            results.setdefault(report, {})[cid] = result
    return results


def project(state, candidates, eligible, selected, retained):
    """Return a detached native Writer triple and an additions-only audit, or raise ValueError."""
    try:
        held = _validate(state, candidates, eligible, selected, retained)
        native = full_writer.project(state)
        singles = _bindings(*native[:2])
        visible = set(native[1].values())
        results = _anchor_results(state, candidates, retained, singles)

        qualified, audit = [], []
        for cid in eligible:
            row = candidates[cid]
            if cid in selected or row in state.answer:
                continue
            path = row["spans"]
            reports = scope_synthesis.keys(state, row)
            if len(reports) != 1 or not held.issuperset(path):
                continue
            report, = reports
            added = [sid for sid in path if sid not in visible]
            anchors = {}
            for anchor, result in results.get(report, {}).items():
                shared = [sid for sid in result if sid in path]
                if shared:
                    anchors[anchor] = shared
            if added and anchors:
                qualified.append(row)
                audit.append(dict(cid=cid, card=f"U{len(singles) + len(qualified)}",
                                  report=report, anchors=anchors, added=added))

        if not qualified or len(singles) + len(qualified) > 10:
            return deepcopy((*native, []))

        payload, aliases, excluded = full_writer.project(
            replace(state, answer=state.answer + qualified))
        expected = dict(singles)
        expected.update((entry["card"], row) for entry, row in zip(audit, qualified))
        require(excluded == native[2] and _bindings(payload, aliases) == expected,
                "Writer projection drift")
        return deepcopy((payload, aliases, excluded, audit))
    except (LookupError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError("malformed Scope or Writer input") from exc
