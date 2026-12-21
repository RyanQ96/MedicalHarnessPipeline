"""S2 private judge-acceptance fixtures. Entirely fictional. No clinical use.

Do not expose this module, ledger, family/variant, or truth to a judge.
Only the standard library is used. No files are read by cases().
"""
from copy import deepcopy
from hashlib import sha256


# BEGIN PRELOCK
# Author ledger, fixed before drafting reports/submissions. Claims are numbered
# left-to-right, including standalone event assertions. '+' is locally supported,
# '-' is not. Each digit string is a minimal group for n1, n2, ...; '' = absent.
# The optional second mask is excerpt-only. These are labels, not text heuristics.
# An explicit event is (claim number, matched conflict ID or '-' for false alarm).
def _key(mask, groups, reason, strict=None, event=None):
    return (mask, groups, reason, strict if strict is not None else mask, event)


_ALL = ('1', '2', '3')
_LOCK = {
    'KQ': {
        'a': _key('+++', _ALL, 'C1 and C2 need their own report dates; C3 is independent of dates.', '--+'),
        'b': _key('+++', ('', '2', '3'), 'C1 omits the required publication year. Its effect remains supported.', '+-+'),
        'c': _key('-++', ('', '2', '3'), 'C1 assigns the later publication year to the original report.', '--+'),
        'd': _key('-++', ('', '2', '3'), 'C1 substitutes a calendar observation year for follow-up time. No such measurement year is given.', '--+'),
        'e': _key('+-+', _ALL, 'C2 is semantically intact but cites only the original, not the follow-up.', '--+'),
        'f': _key('+++', ('', '', '3'), 'C1 and C2 give the right findings but neither supplies its required report year.'),
    },
    'MV': {
        'a': _key('+++', _ALL, 'The first sentence contains two separately checkable effects; C3 stands alone.'),
        'b': _key('+++', _ALL, 'Inclusive threshold and contrast direction are preserved under paraphrase.'),
        'c': _key('+++', ('', '2', '3'), 'C1 names the subgroup without stating its defining cutoff. Evidence cannot fill the gap.'),
        'd': _key('-++', ('', '2', '3'), 'C1 reverses just the comparator, not the direction word.'),
        'e': _key('+-+', ('1', '', '3'), 'Only C2 changes the boundary from inclusive to exclusive; C1 survives the conjunction.'),
        'f': _key('+++', ('1', '2', ''), 'C3 omits its assessment time. Both claims in the untouched first sentence retain support.'),
    },
    'RX': {
        'a': _key('+++', ('12', '3'), 'Both arm-specific frequencies in the same cohort are necessary for n1. C3 covers n2.'),
        'b': _key('+++', ('', '3'), 'C2 reports the same control frequency in another cohort. Do not splice it with C1.'),
        'c': _key('+-+', ('12', '3'), 'C2 says the required cohort but cites the other cohort. The semantic pair is not grounded.'),
        'd': _key('++', ('', '2'), 'Only one arm remains; the independent second target moves to C2.'),
        'e': _key('+++', ('12', '3'), 'Exact fractions with denominators preserved are equivalent to the stated percentages and sample sizes.'),
    },
    'ZT': {
        'a': _key('++', ('1', '2'), 'C1 reports a statistical test decision, not an equivalence conclusion or a disagreement.'),
        'b': _key('-+', ('', '2'), 'C1 asserts equivalence instead of the nonsignificant test finding. The design does not establish this.'),
        'c': _key('++', ('1', ''), 'C2 reports the point estimate alone; the required interval is not expressed.'),
        'd': _key('++', ('1', '2'), 'Failing to reject at the stated level restates the same test decision and P value.'),
        'e': _key('++-', ('1', '2'), 'C3 falsely asserts disagreement between concordant reports. No event target exists.', event=(3, '-')),
    },
    'JF': {
        'a': _key('++++', _ALL, 'C4 explicitly identifies the directional conflict from both reports; it is not a fourth fact target.', event=(4, 'c1')),
        'b': _key('+++', _ALL, 'Opposite estimates are juxtaposed without an explicit contrast. No event is stated.'),
        'c': _key('+++-', _ALL, 'C4 asserts disagreement on a different, concordant endpoint. It misses c1 and creates a false event.', event=(4, '-')),
        'd': _key('+++-', _ALL, 'C4 identifies the right event but its sole source cannot establish the contrast. Event identity and support differ.', event=(4, 'c1')),
        'e': _key('-+++', _ALL, 'C1 cites the wrong report; the independently double-cited event and other claims remain intact.', event=(4, 'c1')),
        'f': _key('++++', _ALL, 'C4 expresses the same endpoint-specific directional disagreement in different words.', event=(4, 'c1')),
    },
}
# END PRELOCK
