"""Separate the source access proof from any association with a fallible lead."""

from . import frame_paths

request = frame_paths.request
_GUIDE = (
    "Fallible navigation only, never evidence. Each [S, phrase] points into a full excerpt. "
    "Each ID in via independently gives access to all quoted sources on that row; "
    "they are alternatives, not matched claims. The card text may describe a different "
    "result or even be wrong. Check the full excerpts on the card you use. Preserve "
    "the study, time, analysis and arm of each result even on a shared line. Do not "
    "combine scopes, count paths as studies, or infer anything from gaps. Answer only "
    "the question concisely, retaining necessary qualifications."
)


def apply(payload, value):
    """Keep the single original proof in audit only, show complete alternatives in W1."""
    out, audit = frame_paths.apply(payload, value)
    if out is payload:
        return payload, audit
    groups = frame_paths._paths(payload)
    rows = []
    for row in out['result_frames']['rows']:
        fields = {role: ref for role, ref in row.items() if role != 'u'}
        required = {s for s, _ in fields.values()}
        allowed = {u for path, ids in groups.items() if required <= path for u in ids}
        if row['u'] not in allowed:
            raise ValueError('detached frame')
        via = [c['id'] for c in payload['cards'] if c['id'] in allowed]
        rows.append(dict(via=via, **fields))
    return dict(payload, result_frames=dict(guide=_GUIDE, rows=rows)), audit
