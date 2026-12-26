"""Pure pre-admission review of a plain QMap completion, in public Writer coordinates."""
import re

from . import _writer_contract as protocol, full_writer


# Recognize one self-contained statistic, never free text, an identifier, a
# replacement estimate, or a qualification of the arm, population or time.
_VALUE = r'[0-9]+(?:\.[0-9]+)?'
_BOUND = rf'[+−-]?{_VALUE}%?'
_INTERVAL = (rf'(?:{_VALUE}% )?(?:CI|confidence interval)[:,=]? *'
             rf'{_BOUND}(?: +to +| *[-–—,] *){_BOUND}')
_STAT = rf'(?:{_INTERVAL}|p *[<=>≤≥] *{_VALUE}|(?:SD|SE) *[=:]? *{_VALUE}%?|n *= *[0-9]+)'
_INSERTION = re.compile(
    rf'(?: \({_STAT}\)|(?<=%) ± *{_VALUE}%?)(?= |, |\.\Z)|, {_STAT}(?=\.\Z)',
    re.I | re.ASCII,
)


def _insertion(first, completed, missing):
    if not first.endswith('.') or not completed.endswith('.'):
        return False
    for match in _INSERTION.finditer(completed):
        if (completed[:match.start()] + completed[match.end():] == first
                and missing <= protocol.numbers(match.group())):
            return True
    return False


def _review(payload, aliases, uses, first, completed):
    if not isinstance(uses, list):
        return dict(reason='invalid_uses')
    if set(first) != {'text', 'spans'} or set(completed) != {'text', 'spans'}:
        return dict(reason='invalid_row')
    # Re-expand the actual draft position. Agreement between the two public
    # paths alone is insufficient: both might point at the same wrong card.
    row, = full_writer.expand(payload, dict(sentences=[dict(uses=uses, text=first['text'])]))
    path = [aliases[s] for s in row['source_ids']]
    if first['spans'] != path or completed['spans'] != path:
        return dict(reason='citation_drift')
    sources = payload['sources']
    w2 = dict(row, text=completed['text'])
    flags = dict(w1_flags=protocol.issues(row, sources), w2_flags=protocol.issues(w2, sources))
    if flags['w1_flags']:
        return dict(flags, reason='dirty_first_draft')
    if flags['w2_flags'] != ['unlocated_number']:
        return dict(flags, reason='other_defect' if flags['w2_flags'] else 'clean_completion')

    support = ' '.join(str(sources[s][k] or '') for s in row['source_ids'] for k in ('title', 'year', 'text'))
    missing = protocol.numbers(w2['text']) - protocol.numbers(support)
    if not missing or missing & protocol.numbers(row['text']):
        return dict(flags, reason='no_new_number')
    if not _insertion(row['text'], w2['text'], missing):
        return dict(flags, reason='unsafe_change')
    return dict(flags, reason='added_statistic', missing=sorted(missing))


def propose(cfg, payload, aliases, snapshot):
    """Return one-based proposals or None outside the plain, no-offer path.

    Pass the exact pre-Writer project() payload and aliases, and a prior
    full_writer event with public first_draft and candidate (W2). No votes
    or state changes. Historical config needs no reversible_completion flag.
    """
    writer = cfg.get('full_writer', {})
    binding = cfg.get('study_binding')
    if (writer.get('enabled') is not True or writer.get('relation_completion') is not True
            or not isinstance(binding, dict) or binding.get('question_conditioned') is not True
            or writer.get('order') != 'uses_first' or snapshot.get('order') != 'uses_first'
            or writer.get('revision') != 'preserve_explicit' or snapshot.get('revision') != 'preserve_explicit'
            or writer.get('outcome_map', 'off') != 'off'
            or any(writer.get(k) for k in ('relation_witnesses', 'inline', 'inline_card_evidence',
                                           'evidence_menu', 'evidence_rebind', 'reminder'))
            or snapshot.get('relation_completion') != dict(status='off_path', plan=None)
            or 'reversible_completion' in snapshot or snapshot.get('aliases') != aliases):
        return None

    uses, first, completed = (snapshot.get(k) for k in ('uses', 'first_draft', 'candidate'))
    if (not all(isinstance(x, list) for x in (uses, first, completed))
            or not 1 <= len(first) == len(completed) == len(uses) <= 10):
        return None
    positions, proposed = [], []
    for i, (ids, before, after) in enumerate(zip(uses, first, completed), 1):
        try:
            if i in snapshot.get('collapsed_uses_positions', []):
                check = dict(reason='collapsed_uses')
            else:
                check = _review(payload, aliases, ids, before, after)
        except (LookupError, TypeError, ValueError, AttributeError):
            check = dict(reason='invalid_binding')
        positions.append(dict(position=i, **check))
        if check['reason'] == 'added_statistic':
            proposed.append(i)
    return dict(positions=positions, proposed=proposed)


def outcome(summary, position):
    """Describe native admission without inferring a vote from a failed call."""
    status = summary.get('status')
    if status is None:
        return summary.get('reason', 'interrupted')
    if status in ('local_unresolved', 'no_valid_input'):
        return status
    if position not in summary['kept']:
        return 'local_rejected'
    if status != 'global_checked':
        return status
    if position not in summary['final_indices']:
        return 'whole_rejected'
    return 'fallback' if summary['fallback'] else 'delivered'
