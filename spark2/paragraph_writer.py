"""T5.2: sentence-first serialization of the T5.1 Writer, not a new pipeline stage."""
from . import result_focus as focus
from .analysis_roles import SOURCES


WRITE_INSTRUCTION = f'''Answer the question directly in one integrated paragraph. Return JSON only.
{SOURCES}
The plan is a navigation aid, not an outline to fill. Check it against the linked source lines.
Choose the most natural sentence order, not map order. Use as many independently citable sentences
as needed, with clear transitions. Cover each requested result once, not one entry per paper or arm.

For EACH sentence first select in cards only the exact displayed finding IDs (P#.F#) that together
support every clause, including each side of a comparison. Do not borrow a neighboring citation.
For endpoint select the E label containing those IDs. If no single group contains them all, use
cross only to join parts of the same result or genuinely compare results split across groups.
Set synthesis=true for a qualitative conclusion relating reports, false for a concrete result
(including combined arms, pooled estimates and direct tests). Then write one sentence in text.
No headings, citation markers, calculations, evidence-availability comments or closing recap.

When comparing studies, say explicitly whether the estimates agree in direction and how magnitude
or strength of evidence compares, as requested and supported. Do this once alongside the evidence,
not in repeated synopses. Distinguish an inconclusive estimate from no effect. Do not treat a recap
as replication. Combine matched arms in one comparison, pairing each value with its own arm; keep
the reported direction, sign and reference, protocol route and duration, and outcome time point.
Never promote a stratum's value to an overall estimate or assign an across-strata result to one
stratum. {focus.BINDING} {focus.CONDITIONS}'''


def _choices(emap):
    return {key: (name, tuple(cid for p in points for cid in p['cards']))
            for key, name, points in focus._groups(emap)}


def writer_plan(emap):
    # Keep the T5.1 user message byte-identical, including the displayed E labels.
    plan, _ = focus.writer_plan(emap)
    choices = _choices(emap)
    ids = dict.fromkeys(cid for _, cards in choices.values() for cid in cards)
    endpoints = list(choices)
    if len(choices) > 1:
        endpoints.append('cross')
    sentence = focus._object(cards=focus._ids(ids, 1), endpoint=focus._choice(endpoints),
                             synthesis=dict(type='boolean'), text=dict(type='string', minLength=1))
    return plan, focus._object(sentences=dict(type='array', minItems=1, items=sentence))


def writer_rows(out, emap):
    """Reject a bad binding as a unit. Never trim, infer or expand a citation."""
    choices = _choices(emap)
    allowed = {cid for _, cards in choices.values() for cid in cards}
    names = {name for name, _ in choices.values()}
    for row in out['sentences']:
        if not isinstance(row, dict) or set(row) != {'cards', 'endpoint', 'synthesis', 'text'}:
            continue
        ids, key = row['cards'], row['endpoint']
        if (not isinstance(ids, list) or not ids or not all(isinstance(c, str) and c in allowed for c in ids)
                or not isinstance(key, str) or not isinstance(row['synthesis'], bool)
                or not isinstance(row['text'], str)):
            continue
        selected = set(ids)
        if key == 'cross':
            if any(selected.issubset(cards) for _, cards in choices.values()):
                continue
            # Do not lend a multi-group row's sources to any one endpoint in relation_edit.
            # A shared card may belong to several groups: key by exact support, not their union.
            endpoint = 'Joint: ' + ', '.join(sorted(selected))
            while endpoint in names:
                endpoint = 'Joint: ' + endpoint
        elif key in choices and selected.issubset(choices[key][1]):
            endpoint = choices[key][0]
        else:
            continue
        yield dict(row, endpoint=endpoint, text=' '.join(row['text'].splitlines()))
