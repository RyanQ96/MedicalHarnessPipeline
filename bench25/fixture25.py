"""Warehouse-only contract tests. No corpus, stored responses or model dependency."""
import json
from medharness.pipeline import State
NORTH = ("At North, scanner versus manual picking increased output by 4 picks/hour "
         "(95% CI 1 to 7), a significant increase.")
SOUTH = ("At South, scanner versus manual picking increased output by 3 picks/hour "
         "(95% CI -1 to 7), a nonsignificant increase.")
WEST = "At West, scanner versus manual picking increased output by 8 picks/hour."
BOTH = ("Scanner versus manual picking had higher estimated output at both sites, "
        "significant at North (4 picks/hour, 95% CI 1 to 7) and nonsignificant "
        "at South (3 picks/hour, 95% CI -1 to 7).")
WRONG = "Only North showed significance, proving that site drove the difference."


def inventory(relation):
    s = State("stock", "Compare scanner versus manual picking across warehouses.")
    for name, line in zip(("North", "South", "West"), (NORTH, SOUTH, WEST)):
        key = name.lower()
        sid, anchor = key + "#a1", key + "#a2"
        code = "DEPOT-" + name.upper()
        s.docs[key] = dict(key=key, pmid=key, title=name + " stock", year=2026,
                           abstract=line + " " + code, pub_types=[])
        for i, text in [(sid, line), (anchor, code)]:
            s.spans[i] = dict(id=i, key=key, section="Abstract", view="abstract", text=text)
        s.answer.append(dict(text=name + " reported a gain.", spans=[sid]))
        s.evidence.append(sid)
        s.events.append(dict(stage="study_map", key=key, registrations={code: [anchor]},
                             sources=[sid, anchor], findings=[dict(result=[sid])], edges={}))
    s.events.append(dict(stage="scope_pool", candidates={}, eligible=[]))
    if relation:
        s.answer.insert(0, dict(text="Output was higher with scanners at all three warehouses.",
                                spans=["north#a1"]))
    return s


def payload(raw):
    return json.loads(json.loads(raw)["messages"][1]["content"])


