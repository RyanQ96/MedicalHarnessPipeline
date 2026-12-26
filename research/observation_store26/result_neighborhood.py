"""S38. Index shared original result excerpts for the native first Writer request."""

from medharness._writer_contract import require

from . import recite_lineage, scope_records, source_companions


_GUIDE = (
    "Read the original excerpt at each result_source_id before using fallible card leads. "
    "One excerpt may contain several observations. Separate analyses, populations, arms, "
    "times and endpoints. Preserve arm order and keep each group's paired statistics "
    "and their uncertainty with the right observation. Cite available conditions using only "
    "the paths of the U cards selected for that sentence. Omit unsupported modifiers. "
    "Never infer agreement or difference from significance alone."
)


def _origins(state, candidates, eligible, selected, retained, baseline):
    """Check the final U/S mapping against S36, allowing only audited S37 replacements."""
    payload, aliases, excluded, companions, repairs = baseline
    original, labels, mixed, additions = source_companions.project(
        state, candidates, eligible, selected, retained)
    require(scope_records._same((aliases, excluded, companions), (labels, mixed, additions)),
            "source or companion mapping drift")

    kept = {recite_lineage._identity(candidates[cid]): cid for cid in retained}
    bindings = source_companions._bindings(original, labels)
    require(len(bindings) == len(original["cards"]), "duplicate Writer card")
    origins = {}
    for uid, row in bindings.items():
        cid = kept.get(recite_lineage._identity(row))
        if cid is not None:
            origins[uid] = cid

    # Only retained singles may be replaced. Replay on the detached reference
    # to check the complete payload without exposing a repaired path.
    cards = {card["id"]: card for card in original["cards"]}
    reverse = {sid: label for label, sid in labels.items()}
    require(len(reverse) == len(labels) and labels.keys() == original["sources"].keys(),
            "ambiguous or missing source")
    for repair in repairs:
        uid = repair["card"]
        require(uid in origins and repair["added"], "invalid repair target or path")
        del origins[uid]
        cards[uid]["text"] = recite_lineage._LEAD
        cards[uid]["source_ids"].extend(reverse[sid] for sid in repair["added"])
    require(scope_records._same(payload, original), "Writer card or source drift")
    for entry in additions:
        uid, cid = entry["card"], entry["cid"]
        require(uid not in origins and bindings[uid] == candidates.get(cid), "bad companion path")
        origins[uid] = cid
    return origins, reverse


def project(state, candidates, eligible, selected, retained, recites):
    """Return the five S37 outputs (only W1 data may grow) and a private row audit."""
    args = state, candidates, eligible, selected, retained
    baseline = recite_lineage.project(*args, recites)
    try:
        origins, reverse = _origins(*args, baseline)
        payload = baseline[0]
        groups = {}
        for card in payload["cards"]:
            uid = card["id"]
            if uid not in origins:
                continue
            row = candidates[origins[uid]]
            key = state.spans[row["spans"][0]]["key"]
            result, _ = scope_records._roles(state.events, row, key)
            for sid in result or ():
                groups.setdefault(sid, []).append((card, len(result)))

        rows, audit = [], []
        for sid, matches in groups.items():
            if len({tuple(card["source_ids"]) for card, _ in matches}) < 2:
                continue
            label = reverse[sid]
            paths = [dict(card=card["id"], result_source_ids=card["source_ids"][:n],
                          context_source_ids=card["source_ids"][n:])
                     for card, n in matches]
            rows.append(dict(result_source_id=label, paths=paths))
            audit.append(dict(result_source_id=label, sid=sid,
                              cids=[origins[path["card"]] for path in paths]))
        if rows:
            payload = dict(payload, result_neighborhoods=dict(guide=_GUIDE, rows=rows))
        return (payload, *baseline[1:], audit)
    except (LookupError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError("malformed result neighborhood mapping") from exc
