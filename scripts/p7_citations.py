"""Independent phase-one citation audit. Never changes sentence or target credit."""

from scripts import p5_blind as blind
from scripts.p5_blind import require


def _layout(row, sources):
    """Number reports by their first appearance in this sentence."""
    first, positions, evidence = {}, [], []
    for sid in row["source_ids"]:
        source = sources[sid]
        key = source["record_id"]
        first.setdefault(key, sid)
        positions.append(list(first).index(key) + 1)
        evidence.append([key, source["text"]])
    return list(first.values()), positions, blind.signature([row["text"], evidence])


def _labels(values, keys, allowed):
    require(type(values) is dict and set(values) == set(keys), "Wrong citation or report membership")
    require(all(v in allowed for v in values.values()), "Invalid citation judgment")
    return [values[k] for k in keys]


def _sentence(row, sources, vote):
    require(type(vote) is dict and set(vote) == {"links", "reports", "cross", "why"}
            and blind.string(vote["why"]), "Incomplete citation ballot")
    heads, positions, fingerprint = _layout(row, sources)
    links = _labels(vote["links"], row["source_ids"], ("relevant", "irrelevant", "uncertain"))
    reports = _labels(vote["reports"], heads, ("full", "partial", "none", "uncertain"))
    cross = vote["cross"]
    require(cross in ("na", "supported", "missing_side", "invalid", "uncertain"), "Invalid relationship")
    for number, verdict in enumerate(reports, 1):
        if verdict in ("full", "partial"):
            require(any(j == number and label == "relevant" for j, label in zip(positions, links)),
                    "Report support needs a relevant cited row")
    require(cross != "supported" or reports.count("full") >= 2, "Missing supported side")
    return dict(links=links, reports=reports, cross=cross, why=vote["why"], fingerprint=fingerprint)


def validate(items, votes):
    """Check one masked reader's read_rows dictionaries before releasing targets."""
    require(items and set(items) == set(votes), "Item membership mismatch")
    out = {}
    for pid, item in items.items():
        vote = votes[pid]
        require(set(vote) == {"item_id", "answers"} and vote["item_id"] == item["item_id"] == pid,
                "Unexpected citation item")
        answers = blind.index(item["answers"], "answer_id")
        ballots = blind.index(vote["answers"], "answer_id", answers)
        for aid, answer in answers.items():
            blind.visible(answer)
            ballot = ballots[aid]
            require(aid not in out and set(ballot) == {"answer_id", "sentences"}
                    and type(ballot["sentences"]) is list
                    and len(ballot["sentences"]) == len(answer["sentences"]), "Answer or sentence mismatch")
            out[aid] = [_sentence(row, answer["sources"], v)
                        for row, v in zip(answer["sentences"], ballot["sentences"], strict=True)]
    return out


def attach(answer, first, sides):
    """After unmasking, join both validated audits via the two first ballots.

    Counts use sentence–excerpt links as units. Relationship flags are per sentence.
    """
    require(len(first) == len(sides) == 2 and first[0]["answer_id"] != first[1]["answer_id"],
            "Two independent readers required")
    readings = []
    for ballot, side in zip(first, sides, strict=True):
        aid = ballot["answer_id"]
        require(aid in side and len(side[aid]) == len(ballot["sentences"]) == len(answer["sentences"]),
                "Unmatched citation audit")
        readings.append(side[aid])
    result = []
    for row, a, b in zip(answer["sentences"], *readings, strict=True):
        heads, positions, fingerprint = _layout(row, answer["sources"])
        require(a["fingerprint"] == b["fingerprint"] == fingerprint, "Citation order or content drift")
        detail = dict(n_reports=len(heads), n_links=len(positions), report_positions=positions,
                      readers=[{k: v for k, v in r.items() if k != "fingerprint"} for r in (a, b)])
        for suffix, test in (("any", any), ("both", all)):
            for label in ("irrelevant", "uncertain"):
                detail[label + "_" + suffix] = sum(test(v == label for v in pair)
                    for pair in zip(a["links"], b["links"], strict=True))
            for label, codes in (("missing_side", ("missing_side",)), ("relation_error", ("missing_side", "invalid"))):
                detail[label + "_" + suffix] = test(r["cross"] in codes for r in (a, b))
        result.append(detail)
    return result
