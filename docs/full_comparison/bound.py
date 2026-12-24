"""Read-only necessary conditions on a terminal 6d9774e State. No semantic classification."""
from dataclasses import replace

from medharness import export, full_writer as fw
from medharness import _writer_contract as p


def _contained(path, anchor):
    remaining = iter(anchor)
    return all(sid in remaining for sid in path)


def _baseline(state):
    """Reject filtered deliveries, unavailable provenance, branch or binding drift."""
    log = state.events[-1]
    if not (log['stage'] == 'full_writer' and log['order'] == 'uses_first'
            and log.get('comparison_fidelity') is True
            and log['revision'] == 'preserve_explicit'
            and log['relation_completion'] == {'status': 'off_path', 'plan': None}
            and log['reason'] == 'delivered' and log['fallback'] is False):
        return 'not_ordinary_delivery'
    n = len(log['first_draft'])
    expected = list(range(1, n + 1))
    if not (1 <= n <= 10 and log['status'] == 'global_checked'
            and log['flags'] == [[] for _ in expected]
            and log['kept'] == log['final_indices'] == expected
            and log['candidate'] == log['admitted'] == state.answer
            and len(state.answer) == n):
        return 'filtered_or_incomplete'
    payload, aliases, excluded = fw.project(replace(state, answer=log['original']))
    if aliases != log['aliases'] or excluded != log['excluded_positions']:
        return 'projection_drift'
    draft = dict(sentences=[dict(uses=u, text=row['text'])
                            for u, row in zip(log['uses'], log['first_draft'], strict=True)])
    bindings = fw.expand(payload, draft)
    evidence = list(log['prior_evidence'])
    for row, before, after in zip(bindings, log['first_draft'], state.answer, strict=True):
        path = [aliases[s] for s in row['source_ids']]
        if not (path == before['spans'] == after['spans']):
            return 'binding_drift'
        if p.issues(dict(text=after['text'], source_ids=row['source_ids']), payload['sources']):
            return 'static_failure'
        evidence.extend(path)
    if list(dict.fromkeys(evidence)) != state.evidence or export.verbatim_issues(state):
        return 'unverifiable_source'
    return None


def ceiling(state):
    """Only D positions, no document contents or conclusions. No nomination, score or mutation.

    A match is compatible with pure repetition, necessary attribution, a different
    outcome or a new exception. It cannot authorize deletion or establish independence.
    """
    def stop(status):
        return dict(status=status, pairs=[])

    try:
        reason = _baseline(state)
        if reason:
            return stop(reason)
        paths = [row['spans'] for row in state.answer]
        reports = [{state.spans[s]['key'] for s in path} for path in paths]
        pairs, seen = [], set()
        for j in reversed(range(len(paths))):
            if len(reports[j]) != 1:
                break
            matches = [i for i in range(j) if reports[i] == reports[j]
                       and _contained(paths[j], paths[i])]
            if not matches:
                break
            if len(matches) != 1 or seen.intersection(reports[j]):
                return stop('ambiguous_or_repeated_side')
            seen.update(reports[j])
            pairs.append([matches[0] + 1, j + 1])
        if len(pairs) < 2:
            return stop('no_multi_report_suffix')
        cut = len(paths) - len(pairs)
        if any(anchor > cut for anchor, _ in pairs):
            return stop('anchor_in_suffix')
        return dict(status='structural_only', pairs=pairs[::-1])
    except (AttributeError, LookupError, TypeError, ValueError):
        return stop('incomplete_provenance')
