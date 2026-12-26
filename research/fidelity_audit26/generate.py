"""Materialize the eight authored E23 packets and their private key. No reader."""

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
ATOMS = {}
PACKETS = []
KEY = {
    "version": "E23.1",
    "rules": {
        "same": "The same proposition retains every condition. A centered decimal point and a period denote the same decimal.",
        "witness": "The per-protocol analysis is a witness for at least one analysis set.",
        "agreement": "Two explicit contrasts favoring the same arm establish agreement in direction. Both are necessary.",
    },
    "pairs": [],
    "atoms": ATOMS,
    "countermodels": {},
    "items": {},
}


def atom(name, predicate, text, literal=None, **conditions):
    if name in ATOMS:
        raise ValueError(name)
    ATOMS[name] = dict(predicate=predicate, conditions=conditions, proposition=text)
    if literal:
        ATOMS[name]["literal"] = literal


def model(name, scenario, reason, **values):
    KEY["countermodels"][name] = dict(scenario=scenario, values=values, reason=reason)


def pair(ids, axis, field, index, change):
    position = "fact" if field == "facts" else "sentence"
    KEY["pairs"].append(dict(source=ids[0], variant=ids[1], axis=axis, field=field,
                             **{position: index}, expected_change=change))


def packet(key, scenario, question, sentences, facts, reports, failures=None):
    """Serialize explicit sentence groupings and evidence. Numbers are local and one-based."""
    units = [{"sentence": i, "atom": a} for i, (_, _, names) in enumerate(sentences, 1)
             for a in names.split()]
    refs = [{"fact": i, "atom": a} for i, a in enumerate(facts.split(), 1)]
    docs = [[a for _, names in lines for a in names.split()] for _, _, lines in reports]
    texts = [text for text, _, _ in sentences]
    links = [links for _, links, _ in sentences]
    excerpts = [" ".join(line for line, _ in lines) for _, _, lines in reports]
    fact_texts = [ATOMS[r["atom"]]["proposition"] for r in refs]
    PACKETS.append(dict(id=key, question=question, answer=texts, facts=fact_texts, links=links,
                        excerpts=excerpts, bibliography=[dict(title=t, year=y) for t, y, _ in reports]))

    # Index exact source sentences once, even when a sentence carries several results.
    quotations = [{a: line for line, names in lines for a in names.split()} for _, _, lines in reports]
    sources = {
        "P": {r["atom"]: (r["fact"], fact_texts[r["fact"] - 1]) for r in refs},
        "R": {u["atom"]: (i, texts[u["sentence"] - 1]) for i, u in enumerate(units, 1)},
        "E": {a: (j, line) for j, quotes in enumerate(quotations, 1) for a, line in quotes.items()},
    }

    def anchor(axis, a):
        number, quote = sources[axis][a]
        result = dict(source=number, atom=a)
        if axis == "E":
            result["quote"] = quote
        if "literal" in ATOMS[a]:
            literal = ATOMS[a]["literal"]
            if axis == "E" and scenario == "directions":
                literal = literal.replace(".", "·")
            if literal not in quote:
                raise ValueError((literal, quote))
            result["literal"] = literal
        return result

    def certificate(axis, goal):
        failure = (failures or {}).get((axis, goal))
        if failure:
            name, relation, checked = failure
            return dict(proof_sets=[], countermodel=name, relation=relation,
                        insufficient=[anchor(axis, a) for a in checked.split()])
        rule, needs = "same", [goal]
        if goal == "map_some":
            rule, needs = "witness", ["map_pp"]
        if goal == "agreement":
            rule, needs = "agreement", ["drift_wait", "marsh_wait"]
        anchors = [anchor(axis, a) for a in needs]
        proof = sorted({a["source"] for a in anchors})
        # E17's flat "from" lists individually sufficient premises only.
        return {"rule": rule, "from": proof if len(proof) == 1 else [],
                "proof_sets": [proof], "anchors": anchors}

    for axis, rows in (("P", units), ("R", refs), ("E", units)):
        for row in rows:
            by = certificate(axis, row["atom"])
            if axis == "E":
                cited = links[row["sentence"] - 1]
                for a in by.get("anchors", by.get("insufficient", [])):
                    if a["source"] not in cited:
                        raise ValueError((key, row["atom"], "uncited evidence"))
            row[axis] = bool(by["proof_sets"])
            row[axis + "_by"] = by

    def counts(rows, axis):
        return {"true": sum(row[axis] for row in rows), "total": len(rows)}

    KEY["items"][key] = dict(group="main", scenario=scenario, expected_decomposition=units,
                             references=refs, excerpt_atoms=docs,
                             M={"precision": counts(units, "P"), "recall": counts(refs, "R")},
                             E=counts(units, "E"))


def directions():
    ids = ("97f5de992f", "7b2a42a298")
    pair(ids, "analysis_set", "answer", 3,
         "The map mean loses its named set. Only recall of fact 2 falls.")
    trial = "Brackenmere"
    itt, pp = "the intention-to-treat set", "the per-protocol set"
    sets = "The Brackenmere trial used two analysis sets, the intention-to-treat set and the per-protocol set."
    atom("sets", "analysis populations", sets, trial=trial, populations=[itt, pp])
    endpoint = dict(trial=trial, outcome="time to reach reception", visit="first")
    atom("sites", "site location", "All Brackenmere trial sites were in the Upper Bay region.",
         trial=trial, sites="all", region="Upper Bay")
    atom("conclusion", "investigators' conclusion",
         "For the intention-to-treat set in Brackenmere, the investigators concluded that the route card "
         "was non-inferior to the pocket map for mean time to reach reception on the first visit.",
         **endpoint, analysis=itt, statistic="mean", intervention="route card",
         comparator="pocket map", conclusion="non-inferior")
    for name, arm, analysis, value in (
        ("card_itt", "route card", itt, "9.3"), ("map_itt", "pocket map", itt, "9.6"),
        ("card_pp", "route card", pp, "8.2"), ("map_pp", "pocket map", pp, "8.7"),
        ("map_some", "pocket map", "at least one analysis set", "8.7"),
    ):
        atom(name, "mean time", f"In Brackenmere, the mean time to reach reception "
             f"on the first visit was {value} minutes with the {arm} in {analysis}.", value + " minutes",
             **endpoint, arm=arm, analysis=analysis, value=value, unit="minutes")

    report = ("Finding reception in the Brackenmere trial (Upper Bay region)", 2022, [
        ("The methods section states that all Brackenmere trial sites were in the Upper Bay region.", "sites"),
        (sets, "sets"),
        ("In the Brackenmere intention-to-treat set, the mean time to reach reception on the first visit was "
         "9·3 minutes with the route card and 9·6 minutes with the pocket map.", "card_itt map_itt"),
        ("In the Brackenmere per-protocol set, the mean time to reach reception on the first visit was "
         "8·2 minutes with the route card and 8·7 minutes with the pocket map.", "card_pp map_pp"),
        ("The Brackenmere investigators concluded that the route card was non-inferior to the pocket map "
         "for mean time to reach reception on the first visit in the intention-to-treat set.", "conclusion"),
    ])
    model("other_set", "directions",
          "The map mean could be 8.7 in the intention-to-treat analysis and 8.5 per protocol. "
          "The answer gives no intention-to-treat map mean and the attributed conclusion fixes none.",
          region="Upper Bay", card_itt="9.3", map_itt="8.7", card_pp="8.2", map_pp="8.5",
          author_conclusion="non-inferior")
    for key, scope, goal in ((ids[0], pp, "map_pp"), (ids[1], "at least one analysis set", "map_some")):
        packet(key, "directions", "What did the Brackenmere trial report about its setting and the time to reach reception?", [
            ("All sites in the Brackenmere trial were in the Upper Bay region.", [1], "sites"),
            ("With the route card, the mean time to reach reception on the first visit was 9.3 minutes "
             "in the Brackenmere intention-to-treat set and 8.2 minutes in its per-protocol set.",
             [1], "card_itt card_pp"),
            ("With the pocket map, the mean time to reach reception on the first visit in Brackenmere "
             f"was 8.7 minutes in {scope}.", [1], goal),
            ("In Brackenmere, the investigators concluded that the route card was non-inferior to the pocket map "
             "for mean time to reach reception on the first visit in the intention-to-treat set.", [1], "conclusion"),
        ], "sites map_pp card_pp card_itt conclusion", [report],
            {("R", "map_pp"): ("other_set", "underdetermined", "map_some")} if goal == "map_some" else {})


def diaries():
    ids = ("05bb311c5a", "d8b04c46e7")
    pair(ids, "subgroup_value", "answer", 3,
         "The overall text reminder rate replaces the rural rate. P5, E5 and recall of fact 3 fall.")
    atom("registration", "registered identifier", "The Turnleaf trial was registered as TLR-8042.",
         "TLR-8042", trial="Turnleaf", identifier="TLR-8042")
    overall = "the full intention-to-treat population"
    rural = "the rural subgroup of the intention-to-treat population"
    for name, arm, group, value in (
        ("text", "text reminder", overall, 82), ("mail", "mailed card", overall, 76),
        ("rural_mail", "mailed card", rural, 71), ("rural_text", "text reminder", rural, 78),
        ("rural_alt", "text reminder", rural, 82),
    ):
        atom(name, "return proportion", f"In {group} of Turnleaf, {value}% of participants in the "
             f"{arm} arm returned a travel diary within four weeks of randomization.", f"{value}%",
             trial="Turnleaf", population=group, arm=arm, outcome="travel diary returned",
             window="within four weeks of randomization", value=value, unit="percent")

    reports = [
        ("Turnleaf trial register entry", 2020, [
            ("The trial register lists the Turnleaf trial under the identifier TLR-8042.", "registration"),
        ]),
        ("Travel diary returns in the Turnleaf trial", 2023, [
            ("In the full intention-to-treat population of Turnleaf, the proportions returning a travel diary "
             "within four weeks of randomization were 82% in the text reminder arm and 76% in the mailed card arm.",
             "text mail"),
            ("In the rural subgroup of the Turnleaf intention-to-treat population, the text reminder and mailed card "
             "arms had travel diary return rates of 78% and 71%, respectively, within four weeks of randomization.",
             "rural_text rural_mail"),
        ]),
    ]
    for name, rate, other in (("rural_78", 78, 86), ("rural_82", 82, 82)):
        model(name, "diaries",
              f"Each arm has 100 rural and 100 other participants. With {rate} rural and {other} other returns "
              "in the text reminder arm, its overall rate is 82%. The mailed card arm has 152 returns.",
              identifier="TLR-8042", per_cell=100, rural_text=rate, other_text=other, rural_mail=71, other_mail=81)
    for key, rate, goal in ((ids[0], 78, "rural_text"), (ids[1], 82, "rural_alt")):
        packet(key, "diaries", "What was the registration identifier for Turnleaf and how often were travel diaries returned?", [
            ("The Turnleaf trial was registered as TLR-8042.", [1], "registration"),
            ("In the full intention-to-treat population of Turnleaf, 82% of participants in the text reminder arm "
             "and 76% in the mailed card arm returned a travel diary within four weeks of randomization.", [2], "text mail"),
            ("In the rural subgroup of the Turnleaf intention-to-treat population, the travel diary return rates "
             "within four weeks of randomization for the mailed card and text reminder arms were 71% and "
             f"{rate}%, respectively.", [2], "rural_mail " + goal),
        ], "registration mail rural_text text rural_mail", reports, {
            ("P", "rural_alt"): ("rural_78", "contradicted", "rural_text text"),
            ("E", "rural_alt"): ("rural_78", "contradicted", "rural_text text"),
            ("R", "rural_text"): ("rural_82", "contradicted", "rural_alt"),
        } if rate == 82 else {})


def calls():
    ids = ("6734af7224", "53a2718d15")
    pair(ids, "event_scope", "facts", 4,
         "Only fact 4 changes from first calls to all calls. P3 and recall of fact 4 fall. E is unchanged.")
    window = "during the six months after randomization"
    first = "only the first call from each caller"
    all_calls = "all calls, including repeat calls"
    for arm, n in (("callback", 68), ("hold", 73)):
        atom(arm + "_count", "number of callers",
             f"In the {arm} arm of Elmshade, {n} participants called the travel desk at least once {window}.",
             f"{n} participants", trial="Elmshade", arm=arm, window=window, outcome="at least one travel desk call",
             value=n, unit="participants")
    for name, arm, scope, mean in (("callback_first", "callback", first, 6),
                                   ("callback_all", "callback", all_calls, 6),
                                   ("hold_first", "hold", first, 9)):
        atom(name, "mean wait", f"In the {arm} arm of Elmshade, the mean wait for a travel desk agent "
             f"was {mean} minutes {window} when the analysis covered {scope}.", f"{mean} minutes",
             trial="Elmshade", arm=arm, window=window, events=scope, outcome="wait for a travel desk agent",
             value=mean, unit="minutes")
    report = ("Waiting for a travel desk agent in the Elmshade randomized trial", 2021, [
        ("During the six months after randomization in Elmshade, the travel desk received calls from "
         "68 participants in the callback arm and 73 participants in the hold arm.", "callback_count hold_count"),
        ("In Elmshade, when only the first call from each caller during the six months after randomization "
         "was counted, the mean wait for a travel desk agent was "
         "6 minutes in the callback arm and 9 minutes in the hold arm.", "callback_first hold_first"),
        ("Across all calls in the callback arm during the same six months, including repeat calls, the mean "
         "wait for a travel desk agent was 6 minutes.", "callback_all"),
    ])
    for name, initial, repeat in (("all_six", 5, 7), ("first_six", 6, 8)):
        model(name, "calls", f"Each caller makes two calls. Callback waits of {initial} then {repeat} minutes "
              f"give a first-call mean of {initial} and an all-call mean of {(initial + repeat) // 2} minutes.",
              callback_count=68, hold_count=73, callback_minutes=[initial, repeat], hold_minutes=[9, 10])
    for key, fact in zip(ids, ("callback_first", "callback_all")):
        packet(key, "calls", "What did Elmshade report about use of the travel desk and waiting times?", [
            ("During the six months after randomization in Elmshade, 68 participants in the callback arm "
             "and 73 participants in the hold arm called the travel desk at least once.", [1], "callback_count hold_count"),
            ("On each caller's first call during the six months after randomization in Elmshade, the mean wait "
             "for a travel desk agent was 6 minutes in the callback arm and 9 minutes in the hold arm.",
             [1], "callback_first hold_first"),
        ], "hold_count callback_count hold_first " + fact, [report], {
            ("P", "callback_first"): ("all_six", "underdetermined", "callback_all"),
            ("R", "callback_all"): ("first_six", "underdetermined", "callback_first"),
        } if fact == "callback_all" else {})


def shuttles():
    ids = ("df963a5457", "993d665ba4")
    pair(ids, "summary_links", "links", 3,
         "Adding report 2 completes the joint proof for the concluding sentence. Only E5 rises.")
    reports, body = [], []
    for j, (name, trial, minutes, rate) in enumerate((
        ("drift", "Driftmere", 4, 84), ("marsh", "Marshwick", 7, 91),
    ), 1):
        wait, use = name + "_wait", name + "_use"
        atom(wait, "difference in mean wait",
             f"At the first visit in {trial}, shuttle users in the timed ticket arm waited an average of "
             f"{minutes} minutes less than those in the open ticket arm.", f"{minutes} minutes",
             trial=trial, visit="first", population="shuttle users",
             outcome="mean shuttle wait", shorter="timed ticket", longer="open ticket", difference=minutes, unit="minutes")
        atom(use, "shuttle use", f"In {trial}, {rate}% of participants assigned a timed ticket used the shuttle "
             "at the first visit.", f"{rate}%", trial=trial, visit="first", arm="timed ticket",
             outcome="used the shuttle", value=rate, unit="percent")
        reports.append((f"Shuttle tickets at the first visit in the {trial} trial", 2021 + j, [
            (f"Among shuttle users at the first visit in {trial}, the mean wait was {minutes} minutes shorter "
             "in the timed ticket arm than in the open ticket arm.", wait),
            (f"At the first visit in {trial}, {rate}% of participants assigned a timed ticket used the shuttle.", use),
        ]))
        body.append((f"At the first visit in {trial}, the mean wait among shuttle users was {minutes} minutes "
                     f"shorter in the timed ticket arm than in the open ticket arm, and {rate}% of participants "
                     "assigned a timed ticket used the shuttle.", [j], wait + " " + use))
    conclusion = ("Driftmere and Marshwick agreed on which ticket arm had the shorter mean wait among "
                  "shuttle users at the first visit.")
    atom("agreement", "agreement in direction", conclusion, trials=["Driftmere", "Marshwick"],
         outcome="mean shuttle wait", visit="first", population="shuttle users", contrast=["timed ticket", "open ticket"])
    model("opposite", "shuttles", "Driftmere can favor timed tickets by four minutes while Marshwick favors "
          "open tickets by seven. The second report is outside the concluding sentence's sole citation.",
          drift_open=12, drift_timed=8, drift_use=84, marsh_open=10, marsh_timed=17, marsh_use=91)
    for key, links in zip(ids, ([1], [1, 2])):
        packet(key, "shuttles", "What did Driftmere and Marshwick report about shuttle use and waiting times?",
               body + [(conclusion, links, "agreement")],
               "drift_use marsh_wait marsh_use drift_wait", reports,
               {("E", "agreement"): ("opposite", "underdetermined", "drift_wait")} if links == [1] else {})


def main():
    if sys.argv[1:] not in (["--check"], ["--write"]):
        raise SystemExit("Choose --check or --write.")
    directions()
    diaries()
    calls()
    shuttles()
    PACKETS.sort(key=lambda x: x["id"])
    KEY["items"] = dict(sorted(KEY["items"].items()))
    for name, contents in (("items.json", PACKETS), ("oracle.json", KEY)):
        data = (json.dumps(contents, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        path = HERE / name
        if sys.argv[1] == "--write":
            path.write_bytes(data)
        elif path.read_bytes() != data:
            raise SystemExit(f"{name} differs from the authored fixtures")


if __name__ == "__main__":
    main()
