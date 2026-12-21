"""Q1 frozen synthetic judge comparison. Pure function: analyze(packet) -> JSON values.

No dispatch, file access, adjudication, score replacement or automatic promotion.
See docs/benchmark/Q1-analyzer.md for denominators and unobservable checks.
"""
from fractions import Fraction as F
from itertools import groupby
from math import sqrt


SETUPS = ("J0", "J1", "J2")
FIELDS = {"claims", "matched", "covered", "semantic", "unsupported", "conflicts", "false_events"}
SETS = ("covered", "semantic", "conflicts")
COUNTS = ("claims", "matched", "unsupported", "false_events")
METRICS = ("gnp", "gnr", "gnf1")
MINIMUM, MAXIMUM = F(95, 100), F(5, 100)


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _object(obj, fields, where):
    _check(type(obj) is dict and obj.keys() == fields, f"{where}: missing or extra keys")


def _text(value):
    return type(value) is str and bool(value.strip())


def _ids(values, where):
    _check(type(values) is list and all(map(_text, values)) and len(values) == len(set(values)),
           f"{where}: invalid or duplicate IDs")
    return frozenset(values)


def _record(data, row, where):
    item = dict(data)
    for k in COUNTS:
        _check(type(item[k]) is int and item[k] >= 0, f"{where}: invalid {k}")
    for k in SETS:
        item[k] = _ids(item[k], where + "." + k)
    _check(item["covered"] <= item["semantic"] <= row["targets"] and item["conflicts"] <= row["events"],
           f"{where}: unknown label or covered without semantic match")
    n, m, u = item["claims"], item["matched"], item["unsupported"]
    _check(m <= n - u and bool(m) == bool(item["covered"]), f"{where}: impossible grounded numerator")
    _check(n or not (item["semantic"] or item["conflicts"] or item["false_events"]), f"{where}: no claims")
    _check(u or item["covered"] == item["semantic"], f"{where}: unexplained support veto")
    return item


def _views(obj, row, source):
    where = f"{source}/{row['qid']}"
    expected = FIELDS | {"strict_excerpt"} | ({"reason"} if source == "truth" else set())
    _object(obj, expected, where)
    if source == "truth":
        _check(_text(obj["reason"]), f"{where}: missing reason")
    patch = obj["strict_excerpt"]
    _check(type(patch) is dict and patch.keys() <= {"matched", "covered", "unsupported"},
           f"{where}: strict branch must preserve inventory, semantics and events")
    _check(not source.startswith("J0") or not patch, f"{where}: J0 is already excerpt-only")
    base = {k: obj[k] for k in FIELDS}
    full = _record(base, row, where)
    strict = _record(base | patch, row, where + "/strict")
    _check(all(strict[k] != full[k] for k in patch), f"{where}: redundant patch field")
    _check(strict["covered"] <= full["covered"] and strict["unsupported"] >= full["unsupported"]
           and strict["matched"] <= full["matched"], f"{where}: strict branch added credit")
    return full, strict


def _validate(packet):
    _object(packet, {"rows", "readings", "pairs"}, "packet")
    _check(type(packet["rows"]) is list and packet["rows"], "empty board")
    catalog, truth = {}, {}
    for raw in packet["rows"]:
        _object(raw, {"qid", "family", "variant", "truth", "targets", "events"}, "row")
        q = raw["qid"]
        _check(all(_text(raw[k]) for k in ("qid", "family", "variant")) and q not in catalog, "bad or duplicate qid")
        row = dict(qid=q, family=raw["family"], variant=raw["variant"], targets=_ids(raw["targets"], q),
                   events=_ids(raw["events"], q))
        _check(row["targets"], f"{q}: no reference targets")
        catalog[q] = row
        truth[q] = _views(raw["truth"], row, "truth")
    _object(packet["readings"], set(SETUPS), "readings")
    readings = {}
    for name, repeats in packet["readings"].items():
        _check(type(repeats) is list and len(repeats) == 2, f"{name}: need exactly two readings")
        readings[name] = []
        for i, votes in enumerate(repeats, 1):
            source = f"{name}.{i}"
            _object(votes, catalog.keys(), source)
            readings[name].append({q: _views(votes[q], row, source) for q, row in catalog.items()})
    pairs, seen = packet["pairs"], set()
    _check(type(pairs) is list, "pairs must be a list")
    for pair in pairs:
        _check(type(pair) is list and len(pair) == 2 and all(_text(q) and q in catalog for q in pair), "unknown pair")
        key = frozenset(pair)
        _check(len(key) == 2 and key not in seen, "self, duplicate or contradictory pair")
        seen.add(key)
    return catalog, truth, readings, pairs


def _ratio(a, b):
    return F(a, b) if b else None


def _task(claims, matched, reference, covered):
    p = _ratio(matched, claims) or F(0)
    r = F(covered, reference)
    return dict(gnp=p, gnr=r, gnf1=2*p*r/(p+r) if p+r else F(0))


def _metrics(catalog, data):
    return {q: _task(v["claims"], v["matched"], len(catalog[q]["targets"]), len(v["covered"])) for q, v in data.items()}


def _pr(tp, fp, fn):
    return dict(tp=tp, fp=fp, fn=fn, predicted=tp+fp, positive=tp+fn,
                precision=_ratio(tp, tp+fp), recall=_ratio(tp, tp+fn), f1=_ratio(2*tp, 2*tp+fp+fn))


def _cells(catalog, a, b, key):
    # a is the oracle (or repeat one); b is the reading (or repeat two).
    field = "events" if key == "conflicts" else "targets"
    n = sum(len(v[field]) for v in catalog.values())
    tp = fp = fn = exact = 0
    for q in catalog:
        x, y = a[q][key], b[q][key]
        tp += len(x & y)
        fp += len(y - x)
        fn += len(x - y)
        exact += x == y
    return dict(**_pr(tp, fp, fn), tn=n-tp-fp-fn, cells=n, agree=n-fp-fn,
                agreement=_ratio(n-fp-fn, n), exact_sets=exact, sets=len(catalog))


def _errors(deltas):
    values = list(deltas)
    n = len(values)
    absolute = sorted(map(abs, values))
    return dict(n=n, signed_sum=sum(values), signed_mean=F(sum(values), n), mae=F(sum(absolute), n),
                p90_abs=absolute[(9*n-1)//10], max_abs=absolute[-1], higher=sum(x > 0 for x in values),
                lower=sum(x < 0 for x in values), equal=values.count(0))


def _ranks(values):
    # Twice the centered midrank. Exact ties, including ties at zero, stay ties.
    ranks = {}
    i = 0
    for _, tied in groupby(sorted(values, key=values.get), values.get):
        group = list(tied)
        for q in group:
            ranks[q] = 2*i + len(group) - len(values)
        i += len(group)
    return ranks


def _spearman(a, b):
    x, y = _ranks(a), _ranks(b)
    norm = sqrt(sum(t*t for t in x.values()) * sum(t*t for t in y.values()))
    return sum(x[q]*y[q] for q in x)/norm if norm else None


def _outcome(gap):
    return "correct" if gap > 0 else "reversal" if gap < 0 else "tie"


def _pairs(pairs, base, measured):
    rows = []
    for hi, lo in pairs:
        x, y = base[hi]-base[lo], measured[hi]-measured[lo]
        rows.append(dict(better=hi, worse=lo, baseline_gap=x, gap=y, gap_delta=y-x,
                         baseline_order=_outcome(x), order=_outcome(y)))
    return dict(n=len(rows), rows=rows,
                **{k: sum(row["order"] == k for row in rows) for k in ("correct", "tie", "reversal")})


def _summary(catalog, data, scores):
    counts = {k: sum(r[k] for r in data.values()) for k in COUNTS}
    counts.update(covered=sum(len(r["covered"]) for r in data.values()),
                  semantic=sum(len(r["semantic"]) for r in data.values()),
                  reference=sum(len(r["targets"]) for r in catalog.values()))
    events = sum(len(r["events"]) for r in catalog.values())
    hits = sum(len(r["conflicts"]) for r in data.values())
    return dict(n=len(data), counts=counts, events=_pr(hits, counts["false_events"], events-hits),
                macro={k: sum(s[k] for s in scores.values())/len(scores) for k in METRICS},
                pooled=_task(counts["claims"], counts["matched"], counts["reference"], counts["covered"]))


def _compare(catalog, a, b, pairs):
    """b minus a, in one view only. A repeat comparison never uses one as the truth."""
    left, right = _metrics(catalog, a), _metrics(catalog, b)
    x = {q: s["gnf1"] for q, s in left.items()}
    y = {q: s["gnf1"] for q, s in right.items()}
    rows, families = {}, {}
    for q, meta in catalog.items():
        families.setdefault(meta["family"], []).append(q)
        differences = {k: dict(added=sorted(b[q][k]-a[q][k]), lost=sorted(a[q][k]-b[q][k])) for k in SETS}
        delta = {k: b[q][k]-a[q][k] for k in COUNTS} | {k: right[q][k]-left[q][k] for k in METRICS}
        rows[q] = dict(family=meta["family"], variant=meta["variant"], sets=differences, delta=delta,
                       reference=len(meta["targets"]), event_reference=len(meta["events"]),
                       baseline=left[q], measured=right[q], baseline_counts={k: a[q][k] for k in COUNTS},
                       counts={k: b[q][k] for k in COUNTS}, target_ids={k: sorted(b[q][k]) for k in SETS})
    groups = {}
    for name, ids in families.items():
        groups[name] = dict(qids=ids, gnf1=_errors(y[q]-x[q] for q in ids),
                            rank=_spearman({q: x[q] for q in ids}, {q: y[q] for q in ids}))
    errors = {k: _errors(r["delta"][k] for r in rows.values()) for k in (*COUNTS, *METRICS)}
    return dict(rows=rows, families=groups, rank=_spearman(x, y), pairs=_pairs(pairs, x, y), errors=errors,
                grounded=_cells(catalog, a, b, "covered"), semantic=_cells(catalog, a, b, "semantic"),
                conflict_ids=_cells(catalog, a, b, "conflicts"), task=_summary(catalog, b, right))


def _minimum(value):
    return value is not None and value >= MINIMUM


def _setup(catalog, truth, votes, pairs):
    reps = [_compare(catalog, truth, v, pairs) for v in votes]
    between = _compare(catalog, votes[0], votes[1], pairs)
    between["flips"] = {q: r["sets"] for q, r in between["rows"].items()
                        if any(d["added"] or d["lost"] for d in r["sets"].values())}
    between["count_flips"] = {q: {k: r["delta"][k] for k in COUNTS if r["delta"][k]}
                              for q, r in between["rows"].items() if any(r["delta"][k] for k in COUNTS)}
    between["pair_changes"] = [p for p in between["pairs"]["rows"] if p["order"] != p["baseline_order"]]
    agreement = between["grounded"]["agreement"]
    repeat_mae = between["errors"]["gnf1"]["mae"]
    gates = dict(target_repeat_agreement=_minimum(agreement), repeat_gnf1_mae=repeat_mae <= MAXIMUM)
    for i, rep in enumerate(reps, 1):
        g = rep["grounded"]
        rep["gates"] = dict(zero_grounded_fp_screen=g["fp"] == 0,
                            grounded_precision=_minimum(g["precision"]), grounded_recall=_minimum(g["recall"]),
                            gnf1_mae=rep["errors"]["gnf1"]["mae"] <= MAXIMUM,
                            no_pair_reversal=bool(pairs) and rep["pairs"]["reversal"] == 0)
        rep["review"] = {q: {k: r["sets"][k]["added"] for k in ("covered", "semantic")}
                         for q, r in rep["rows"].items() if r["sets"]["covered"]["added"] or r["sets"]["semantic"]["added"]}
        gates[f"repeat_{i}"] = all(rep["gates"].values())
    priority = [max(rep["grounded"][k] for rep in reps) for k in ("fp", "fn")]
    priority += [max(rep["errors"]["gnf1"]["mae"] for rep in reps), repeat_mae]
    return dict(repetitions=reps, repeat=between, gates=gates, numeric_candidate=all(gates.values()),
                priority=priority, requires_manual_review=True,
                unverified=dict(no_invented_condition=None, unambiguous_gold=None, independent_signed_reads=None))


def _branch(catalog, truth, readings, pairs, view):
    oracle = {q: v[view] for q, v in truth.items()}
    setups = {name: _setup(catalog, oracle, [{q: v[view] for q, v in r.items()} for r in readings[name]], pairs)
              for name in SETUPS}
    out = dict(oracle=_summary(catalog, oracle, _metrics(catalog, oracle)), setups=setups, diagnostic_only=bool(view))
    if view == 0:
        candidates = [name for name in SETUPS if setups[name]["numeric_candidate"]]
        key = lambda name: setups[name]["priority"]
        out.update(candidates=candidates,
                   pre_cost_order=[list(g) for _, g in groupby(sorted(candidates, key=key), key)])
    return out


def _json(value):
    if isinstance(value, F):
        return float(value)
    if isinstance(value, dict):
        return {k: _json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json(v) for v in value]
    return value


def analyze(packet):
    """Reject the whole malformed packet. Never pool, substitute or pick a repetition."""
    catalog, truth, readings, pairs = _validate(packet)
    return _json(dict(full_submission=_branch(catalog, truth, readings, pairs, 0),
                      strict_excerpt=_branch(catalog, truth, readings, pairs, 1),
                      thresholds=dict(min_grounded_precision_recall_agreement=MINIMUM,
                                      max_per_read_and_repeat_gnf1_mae=MAXIMUM, max_reversals=0,
                                      max_grounded_fp_conservative=0),
                      manual_gates=["Check every critical control and omitted condition against the original text.",
                                    "Unresolved material truth ambiguity blocks qualification.",
                                    "Verify signed votes, independence, billing and fixed real-text safety/consistency."],
                      status="Synthetic screen only. No qualification or promotion decision."))
