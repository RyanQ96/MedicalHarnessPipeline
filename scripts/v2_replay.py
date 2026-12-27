"""Deterministic replay of the rule-level decisions on recorded traces: a base git revision vs the working tree.

On the recorded LLM outputs of every runs/v2-*/traces/*.json this re-runs, with each version's own functions, the
decisions that need no model:
  read     label validation and identity unit (per read, round 1 and follow-up)
  card     evidence repair and hard reject (per reader finding)
  sentence number checks and verify resolution (per draft sentence; recorded cards and verdicts held fixed)
  guard    the identity guard (per pre-guard sentence: recorded final + recorded identity drops)
It prints flip counts and writes every flip, with the texts needed to audit it, to --out.

usage: .venv/bin/python scripts/v2_replay.py --base 6cf7a53d --out /tmp/replay.json [--new REV] [--runs 'runs/v2-*']
"""
import argparse
import collections
import glob
import importlib
import importlib.util
import inspect
import json
import os
import re
import subprocess
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def load_rev(rev, tag):
    """spark2/text.py + spark2/pipeline.py at git revision `rev`, loaded as package `tag` (prompts shared)."""
    pkg = types.ModuleType(tag)
    pkg.__path__ = []
    sys.modules[tag] = pkg
    sys.modules[f"{tag}.prompts"] = importlib.import_module("spark2.prompts")
    d = tempfile.mkdtemp(prefix=f"replay_{tag}_")
    for f in ("text", "pipeline"):
        src = subprocess.check_output(["git", "show", f"{rev}:spark2/{f}.py"], text=True)
        path = os.path.join(d, f"{f}.py")
        with open(path, "w") as fh:
            fh.write(src)
        spec = importlib.util.spec_from_file_location(f"{tag}.{f}", path)
        m = importlib.util.module_from_spec(spec)
        m.__package__ = tag
        sys.modules[f"{tag}.{f}"] = m
        spec.loader.exec_module(m)
    return sys.modules[f"{tag}.pipeline"]


def replay_read(M, out, pk, question, plan=None):
    args = (dict(out["study"]), pk, {M._norm_id(question)})
    if "study_names" in inspect.signature(M._validate_label).parameters:
        names = {c for n in M._study_names(plan or {}) if M._name_shaped(n) for c in [M._core_name(n)] if len(M._norm_id(c)) >= 3}
        args += (names,)
    study, bad, ident, ay = M._validate_label(*args)
    units = {u["id"]: u for u in pk["units"]}
    takes_title = "title" in inspect.signature(M._repair_evidence).parameters
    cards = {}
    for j, f in enumerate(out.get("findings", []), 1):
        ev = [s for s in f.get("evidence", []) if s in units]
        ctx = [s for s in f.get("context", []) if s in units and s not in ev]
        if not ev or not f.get("claim"):
            continue
        claim = f["claim"].strip()
        for n in bad:
            claim = re.sub(re.escape(n), ay or "this study", claim, flags=re.I)
        args = (claim, ev, ctx, units) + ((pk.get("title") or "",) if takes_title else ())
        ev2, ctx2, unfound, repaired = M._repair_evidence(*args)
        if ident and ident not in ev2 and ident not in ctx2:
            ctx2 = ctx2 + [ident]
        cards[j] = dict(claim=claim, ev=ev2, ctx=ctx2, unfound=unfound, reject=bool(M._hard_reject(unfound)))
    return dict(label=study.get("label"), bad=bad, ident=ident, cards=cards)


def verify_names(M, plan, cards):
    lab = {n for c in cards for n in M._label_names((c.get("study") or {}).get("label"))}
    if hasattr(M, "_core_name"):
        return {c for n in M._study_names(plan) for c in [M._core_name(n)] if len(M._norm_id(c)) >= 3} | lab
    return M._study_names(plan) | lab


def guard_names(M, plan, cards):
    if hasattr(M, "_core_name"):
        return {c for n in M._study_names(plan, cards) if M._name_shaped(n)
                for c in [M._core_name(n)] if len(M._norm_id(c)) >= 3}
    if hasattr(M, "_name_shaped"):
        return {n for n in M._study_names(plan, cards) if M._name_shaped(n)}
    return M._study_names(plan, cards)


def decide(M, pipe, s, v, names, cards_by_id, packets_by_key):
    """The verify-resolution branch a draft sentence takes (mirrors Pipeline.run)."""
    rev = (v.get("revised") or "").strip()
    ev_text = " ".join(pipe._excerpt_block(cards_by_id[c], packets_by_key) for c in s["cards"])
    extra = M._number_units(s["text"], ev_text, s["cards"], cards_by_id, packets_by_key)
    if extra:
        ev_text += " " + " ".join(u["text"] for k, ids in extra.items() for u in packets_by_key[k]["units"] if u["id"] in ids)
    flagged = M.unsupported_numbers(s["text"], ev_text)
    if hasattr(M, "_resolve_sentence"):
        act, _ = M._resolve_sentence(s["text"], v.get("verdict"), v.get("revised"), names, ev_text,
                                     M._identity_text(s["cards"], cards_by_id, packets_by_key))
        return act, flagged
    ok_nums = not M._hard_reject(flagged)
    if rev and M._same_text(rev, s["text"]):
        v = dict(v, verdict="supported")
    ev_norm = f" {M._norm_id(ev_text)} "
    stripped = [n for n in names if f" {M._norm_id(n)} " in f" {M._norm_id(s['text'])} "
                and f" {M._norm_id(n)} " not in f" {M._norm_id(rev)} "] if rev else []
    name_alarm = bool(stripped) and all(f" {M._norm_id(n)} " in ev_norm for n in stripped)
    if name_alarm and ok_nums and M._revision_ok(rev, s["text"], ev_text):
        return "keep_name", flagged
    if v.get("verdict") in ("supported", "error") and ok_nums:
        return "keep", flagged
    if (rev and not M._same_text(rev, s["text"]) and not M.META.search(rev) and M._revision_ok(s["text"], rev, ev_text)
            and not M._hard_reject(M.unsupported_numbers(rev, ev_text))):
        return "revise", flagged
    return ("drop" if ok_nums else "number_drop"), flagged


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="6cf7a53d")
    ap.add_argument("--new", default=None, help="git revision; default: the working tree")
    ap.add_argument("--runs", default="runs/v2-*")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    B = load_rev(a.base, "spark2_base")
    if a.new:
        N = load_rev(a.new, "spark2_new")
    else:
        import spark2.pipeline as N
    pipes = {id(M): M.Pipeline(None, None, None) for M in (B, N)}
    try:
        from medharness.index import pubmed
        ix = pubmed("data/index/pubmed")
    except Exception as e:  # without the index, collective authors past the 4th are invisible
        print("WARNING: no pubmed index, using the 4 authors stored in traces:", e)
        ix = None
    acache = {}

    def full_authors(pk):
        k = pk.get("pmid")
        if not k or ix is None:
            return pk.get("authors") or []
        if k not in acache:
            d = ix.get("pmid", str(k))
            acache[k] = (d or {}).get("authors") or pk.get("authors") or []
        return acache[k]

    C = collections.Counter()
    flips = collections.defaultdict(list)
    seen_reads = set()
    runs = sorted(d for d in glob.glob(a.runs) if glob.glob(f"{d}/traces/*.json"))
    for run in runs:
        for f in sorted(glob.glob(f"{run}/traces/*.json")):
            try:
                tr = json.load(open(f))
            except Exception:
                continue
            if "packets" not in tr or "cards" not in tr:
                continue
            tag = f"{os.path.basename(run)}:{tr['qid']}"
            C["traces"] += 1
            pks = {p["key"]: dict(p, authors=full_authors(p)) for p in tr["packets"]}
            # ---- read + card level
            for r in list(tr.get("reads", [])) + list((tr.get("followup") or {}).get("reads", [])):
                out = r.get("out") or {}
                if not out.get("study") or r.get("key") not in pks:
                    continue
                sig = (r["key"], json.dumps(out, sort_keys=True))
                if sig in seen_reads:
                    continue
                seen_reads.add(sig)
                pk = pks[r["key"]]
                units = {u["id"]: u["text"] for u in pk["units"]}
                o, n = replay_read(B, out, pk, tr["question"], tr.get("plan")), replay_read(N, out, pk, tr["question"], tr.get("plan"))
                C["reads"] += 1
                base = dict(run=tag, paper=r["key"], title=pk.get("title"), raw_label=out["study"].get("label"))
                if o["bad"] != n["bad"]:
                    C["read:label_change"] += 1
                    flips["label_change"].append(dict(base, old_label=o["label"], new_label=n["label"],
                                                      old_bad=o["bad"], new_bad=n["bad"]))
                if o["ident"] != n["ident"]:
                    kind = "none->unit" if o["ident"] is None else ("unit->none" if n["ident"] is None else "unit->other")
                    C[f"read:ident_{kind}"] += 1
                    flips[f"ident_{kind}"].append(dict(base, label=n["label"], old=o["ident"], old_text=units.get(o["ident"]),
                                                       new=n["ident"], new_text=units.get(n["ident"])))
                elif n["ident"]:
                    C["read:ident_same"] += 1
                for j in sorted(set(o["cards"]) | set(n["cards"])):
                    oc, nc = o["cards"].get(j), n["cards"].get(j)
                    C["cards"] += 1
                    if not oc or not nc:
                        C["card:presence_change"] += 1
                        continue
                    if oc["reject"] != nc["reject"]:
                        kind = "kept->rejected" if nc["reject"] else "rejected->kept"
                        C[f"card:{kind}"] += 1
                        flips[f"card_{kind}"].append(dict(base, claim=nc["claim"], old_unfound=oc["unfound"],
                                                          new_unfound=nc["unfound"],
                                                          ev_text=[units.get(x) for x in nc["ev"] + nc["ctx"]]))
                    elif oc["ev"] != nc["ev"] or oc["ctx"] != nc["ctx"]:
                        C["card:units_change"] += 1
                        flips["card_units_change"].append(dict(base, claim=nc["claim"], old_ev=oc["ev"], new_ev=nc["ev"],
                                                               old_ctx=oc["ctx"], new_ctx=nc["ctx"],
                                                               added=[units.get(x) for x in set(nc["ev"] + nc["ctx"]) - set(oc["ev"] + oc["ctx"])],
                                                               removed=[units.get(x) for x in set(oc["ev"] + oc["ctx"]) - set(nc["ev"] + nc["ctx"])]))
                    if oc["reject"]:
                        C["card:old_rejected"] += 1
                    if nc["reject"]:
                        C["card:new_rejected"] += 1
            # ---- sentence level (recorded cards + verdicts held fixed)
            cards_by_id = {c["id"]: c for c in tr["cards"]}
            plan = tr.get("plan") or {}
            draft, verdicts = tr.get("draft") or [], tr.get("verify") or []
            if draft and len(verdicts) == len(draft):
                vn = {id(M): verify_names(M, plan, tr["cards"]) for M in (B, N)}
                for s, v in zip(draft, verdicts):
                    if not s.get("cards") or any(c not in cards_by_id for c in s["cards"]):
                        continue
                    C["sentences"] += 1
                    od, of = decide(B, pipes[id(B)], dict(s), dict(v or {}), vn[id(B)], cards_by_id, pks)
                    nd, nf = decide(N, pipes[id(N)], dict(s), dict(v or {}), vn[id(N)], cards_by_id, pks)
                    if od != nd:
                        C[f"sentence:{od}->{nd}"] += 1
                        flips["sentence"].append(dict(run=tag, text=s["text"], verdict=(v or {}).get("verdict"),
                                                      revised=(v or {}).get("revised"), old=od, new=nd,
                                                      old_flagged=of, new_flagged=nf))
            # ---- identity guard on the pre-guard sentences
            pre = [dict(text=s["text"], cards=s["cards"]) for s in tr.get("final", [])] + \
                  [dict(text=s["text"], cards=s["cards"]) for s in tr.get("identity_drops", [])]
            pre = [s for s in pre if s.get("cards") and all(c in cards_by_id for c in s["cards"])]
            if pre:
                gn = {id(M): guard_names(M, plan, tr["cards"]) for M in (B, N)}
                for s in pre:
                    C["guard_sentences"] += 1
                    ob = B._named_mismatch(s["text"], s["cards"], cards_by_id, pks, gn[id(B)])
                    nb = N._named_mismatch(s["text"], s["cards"], cards_by_id, pks, gn[id(N)])
                    if bool(ob):
                        C["guard:old_drops"] += 1
                    if bool(nb):
                        C["guard:new_drops"] += 1
                    if bool(ob) != bool(nb):
                        kind = "drop->keep" if ob else "keep->drop"
                        C[f"guard:{kind}"] += 1
                        flips[f"guard_{kind}"].append(dict(run=tag, text=s["text"], old_names=ob, new_names=nb,
                                                           labels=[(cards_by_id[c].get("study") or {}).get("label") for c in s["cards"]]))
    print(json.dumps(dict(sorted(C.items())), indent=1))
    with open(a.out, "w") as fh:
        json.dump(dict(counts=C, flips=flips, base=a.base, new=a.new or "worktree", runs=runs), fh, indent=1, default=str)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
