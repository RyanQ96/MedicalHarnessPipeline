"""S37. Offer an optional comparison using only results already visible in S36."""

from medharness import relation_witnesses as rw
from medharness._writer_contract import require

from . import scope_records, source_companions


_LEAD = (
    "Compare these reports only if the cited results address the same question. "
    "Describe each finding and its uncertainty. A difference in statistical significance "
    "alone does not establish a difference in effects."
)


def _identity(row):
    return row["text"], tuple(row["spans"])


def _path(state, row, cited):
    """Group addresses in first-report order and collect every address for replay."""
    require(isinstance(row, dict) and row.keys() == {"text", "spans"}
            and type(row["text"]) is str and row["text"].strip(), "invalid recite row")
    require(source_companions._ids(row["spans"], "recite path"), "empty recite path")
    reports = {}
    for sid in row["spans"]:
        key = state.spans.get(sid, {}).get("key")
        require(type(key) is str and key.strip(), "missing recite source or report")
        cited.setdefault(key, set()).add(sid)
        reports.setdefault(key, []).append(sid)
    return reports


def _history(state, recites):
    """Replay both paths, including unused records. Never choose between equal after-rows."""
    require(type(recites) is list, "invalid recites")
    origins, cited, history = set(), {}, {}
    for entry in recites:
        require(isinstance(entry, dict) and entry.keys() == {"origin", "before", "after"},
                "invalid recite")
        origin = entry["origin"]
        require(type(origin) is str and origin.strip() and origin not in origins,
                "invalid or repeated recite origin")
        origins.add(origin)
        before, after = entry["before"], entry["after"]
        reports = _path(state, before, cited)
        remaining = _path(state, after, cited)
        require(before["text"] == after["text"] and before["spans"] != after["spans"],
                "expected unchanged wording and a changed path")
        identity = _identity(after)
        if (identity in history or len(reports) not in (2, 3)
                or len(remaining) != 1 or not remaining.keys() <= reports.keys()):
            history[identity] = None
        else:
            current, = remaining
            history[identity] = origin, current, reports
    for key, ids in cited.items():
        scope_records._validate_sources(state, key, ids)
    return history


def _donors(reports, current, verified):
    """A second matching SID or a second card for the same SID vetoes the whole lead."""
    donors = []
    for key, path in reports.items():
        if key == current:
            continue
        matches = [(uid, sid) for sid in path for uid in verified.get(sid, ())]
        if len(matches) != 1:
            return None
        (uid, sid), = matches
        donors.append(dict(report=key, card=uid, sid=sid))
    return donors


def _validate_maps(state, active):
    """Prevent substring matches and missing-key insertions during rw.index."""
    for node in state.events:
        if node["stage"] != "study_map" or node.get("error"):
            continue
        key = node.get("key")
        require(type(key) is str and key.strip(), "invalid map key")
        if key not in active:
            continue
        sources = source_companions._ids(node.get("sources"), "map sources")
        findings, edges = node.get("findings"), node.get("edges")
        registrations = node.get("registrations")
        require(type(findings) is list and isinstance(edges, dict)
                and isinstance(registrations, dict), "invalid study map")
        for finding in findings:
            source_companions._ids(finding.get("result"), "map results")
        for links in edges.values():
            source_companions._ids(links, "map edges")
        for links in registrations.values():
            require(type(links) is list, "invalid registration links")
            for sid in links:
                span = state.spans.get(sid)
                if sid in sources and span:
                    require({"key", "id", "text"} <= span.keys(), "incomplete registration source")


def _repair(state, payload, aliases, rows, matches):
    # Only retained native singles can contribute a registered result.
    active = {key for _, _, reports in matches.values() for key in reports}
    keys = {uid: state.spans[row["spans"][0]]["key"] for uid, row in rows.items()}
    cards = {card["id"]: card for card in payload["cards"] if keys.get(card["id"]) in active}
    _validate_maps(state, active.intersection(keys.values()))
    options, identities = rw.index(state, dict(payload, cards=list(cards.values())), aliases)
    registered = {}
    for side in options.values():
        registered.setdefault(side["card"], set()).add(aliases[side["result"]])

    targets = {}
    for uid, (origin, current, reports) in matches.items():
        if (uid in registered and reports.keys() <= identities.keys()
                and rw.distinct(reports, identities)):
            targets[uid] = origin, current, reports

    # Freeze the donor pool before editing anything. A target cannot supply another target.
    verified = {}
    for uid, results in registered.items():
        if uid in targets:
            continue
        checked, _ = scope_records._roles(state.events, rows[uid], keys[uid])
        for sid in results.intersection(checked or ()):
            verified.setdefault(sid, []).append(uid)

    held = set(state.evidence)
    repairs = []
    for uid, (origin, current, reports) in targets.items():
        donors = _donors(reports, current, verified)
        if not donors:
            continue
        card = cards[uid]
        prefix = card["source_ids"]
        extra = [s for donor in donors for s in cards[donor["card"]]["source_ids"]]
        path = list(dict.fromkeys(prefix + extra))
        added = [aliases[s] for s in path[len(prefix):]]
        if not held.issuperset(added):
            continue
        card.update(text=_LEAD, source_ids=path)
        repairs.append(dict(origin=origin, card=uid, report=current, donors=donors, added=added))
    return repairs


def project(state, candidates, eligible, selected, retained, recites):
    """Return the detached S36 projection with qualifying U slots replaced, plus a private audit."""
    baseline = source_companions.project(state, candidates, eligible, selected, retained)
    payload, aliases, _, companions = baseline
    try:
        history = _history(state, recites)
        # S36 enforces unique rows in candidates and answer. Resolve its final S labels
        # before joining, since a companion may renumber every source.
        kept = {_identity(candidates[cid]) for cid in retained}
        appended = {entry["card"] for entry in companions}
        rows, matches = {}, {}
        for uid, row in source_companions._bindings(payload, aliases).items():
            identity = _identity(row)
            if uid in appended or identity not in kept:
                continue
            rows[uid] = row
            if history.get(identity):
                matches[uid] = history[identity]
        if not matches:
            return (*baseline, [])
        repairs = _repair(state, payload, aliases, rows, matches)
        return (*baseline, repairs)
    except (LookupError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError("malformed recite or source history") from exc
