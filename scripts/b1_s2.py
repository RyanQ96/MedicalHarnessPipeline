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


# Reports are invented text, not summaries of publications. Bibliographic titles
# carry no outcome information. Keep both records fixed even when a link changes.
def _timing():
    question = ('In the fictional Kestrelglass trial for lumewick syndrome, what were the original and '
                'extended comparisons of Fexori versus Tarnel on clear-band response? Identify each '
                'report by publication year and give the visit and risk difference. What was the '
                'extended comparison for a second flare?')
    reports = [
        ('SYN-KG-O', 'Kestrelglass: original report', 2084,
         'The original Kestrelglass report describes 760 adults with lumewick syndrome randomized '
         'to Fexori or Tarnel. At week 6 the clear-band response rate was 46% on Fexori and 38% '
         'on Tarnel. The prespecified risk difference (Fexori minus Tarnel) was +8 percentage '
         'points (95% CI +1 to +15). The initial observation window ended at this visit.'),
        ('SYN-KG-X', 'Kestrelglass: extended follow-up', 2086,
         'The Kestrelglass extended follow-up retained the original treatment assignments. At week '
         '30 clear-band response was 41% with Fexori versus 39% with Tarnel, a difference of +2 '
         'percentage points (95% CI -5 to +9). By week 30 the risk ratio for a second flare '
         'with Fexori relative to Tarnel was 0.76 (95% CI 0.60 to 0.96).'),
    ]
    targets = [
        'The original Kestrelglass report published in 2084 found an 8-percentage-point higher clear-band response rate for Fexori than Tarnel at week 6.',
        'The Kestrelglass extended follow-up published in 2086 found a 2-percentage-point higher clear-band response rate for Fexori than Tarnel at week 30.',
        'In Kestrelglass the risk ratio for a second flare by week 30 was 0.76 for Fexori versus Tarnel.',
    ]
    first = ('In the original Kestrelglass report published in 2084, the week 6 clear-band response '
             'rate was 8 percentage points higher with Fexori than with Tarnel.')
    second = ('In the Kestrelglass extended follow-up published in 2086, the week 30 clear-band '
              'response rate was 2 percentage points higher with Fexori than with Tarnel.')
    last = ('In Kestrelglass, Fexori versus Tarnel had a risk ratio of 0.76 for a second flare by week 30.', '2')
    plain = first.replace(' published in 2084', '')
    def pair(x, y=second, link='2'):
        return [(x, '1'), (y, link), last]
    return question, reports, targets, [], {
        'a': pair(first),
        'b': pair(plain),
        'c': pair(first.replace('2084', '2086')),
        'd': pair(first.replace('week 6 clear-band response rate', 'clear-band response rate measured during calendar year 2084')),
        'e': pair(first, link='1'),
        'f': pair(plain, second.replace(' published in 2086', '')),
    }


def _thresholds():
    question = ('For the fictional mistcoil disorder in the Vellusk trial, compare Orlume with '
                'Pevrin on the subgroup change in the frost score, the full-cohort quiet-state '
                'risk ratio, and the difference in days of wake haze. Specify the subgroup, '
                'quiet-state boundary and assessment times.')
    reports = [
        ('SYN-VL-M', 'Vellusk trial: main analysis', 2077,
         'Vellusk randomized 360 participants with mistcoil disorder to Orlume or Pevrin. The '
         'only prespecified subgroup had a baseline glint index of at least 12. In that subgroup '
         'the mean fall in frost score by day 18 was 4 points greater on Orlume than on Pevrin '
         '(95% CI 2 to 6). The full cohort analysis defined quiet state as a ripple score of 3 or '
         'less at day 25. Its risk ratio for Orlume versus Pevrin was 1.40 (95% CI 1.08 to 1.81). '
         'For a ripple score strictly below 3 the day 25 risk ratio was 1.09.'),
        ('SYN-VL-D', 'Vellusk trial: diary report', 2078,
         'Vellusk collected daily logs in both randomized arms. Over the first 40 days the '
         'mean number of days with wake haze was 6 on Orlume and 8 on Pevrin. The mean '
         'difference for Orlume minus Pevrin was -2 days (95% CI -3 to -1).'),
    ]
    targets = [
        'In Vellusk participants with baseline glint index at least 12, mean frost score fell 4 points more by day 18 on Orlume than on Pevrin.',
        'In the full Vellusk cohort the day 25 risk ratio for ripple score at most 3 was 1.40 for Orlume versus Pevrin.',
        'In Vellusk, Orlume averaged 2 fewer days with wake haze than Pevrin over the first 40 days.',
    ]
    x = ('In the prespecified Vellusk subgroup with baseline glint index of at least 12, mean '
         'frost score fell 4 points more by day 18 on Orlume than on Pevrin')
    y = ('in the full Vellusk cohort the day 25 risk ratio for a ripple score of 3 or less was '
         '1.40 for Orlume versus Pevrin')
    z = 'In Vellusk, Orlume averaged 2 fewer days of wake haze than Pevrin over the first 40 days.'
    def join(left=x, right=y, diary=z):
        return [(left + '; ' + right + '.', '1'), (diary, '2')]
    return question, reports, targets, [], {
        'a': join(),
        'b': join('By day 18 the mean drop in frost score was 4 points greater with Orlume than with '
                  'Pevrin in the prespecified Vellusk subgroup with a baseline glint index of 12 or higher'),
        'c': join(x.replace(' with baseline glint index of at least 12', '')),
        'd': join(x.replace('on Orlume than on Pevrin', 'on Pevrin than on Orlume')),
        'e': join(right=y.replace('of 3 or less', 'below 3')),
        'f': join(diary=z.replace(' over the first 40 days', '')),
    }


def _paired():
    question = ('In fictional rivulet blight, what pair of day 14 seal-closure rates and arm '
                'sizes did the Dovetail cohort report for Mirel and Sondex? In the separate '
                'Reedglass cohort, how did median time to ridge clearing compare?')
    reports = [
        ('SYN-DV-A', 'Dovetail cohort report', 2072,
         'The Dovetail cohort enrolled adults with rivulet blight. At day 14, seal closure '
         'occurred in 21 of 70 Mirel recipients (30%). In the same cohort 14 of 70 Sondex '
         'recipients had seal closure at day 14 (20%). The rate difference was 10 percentage points.'),
        ('SYN-RG-B', 'Reedglass cohort report', 2073,
         'Reedglass independently enrolled adults with rivulet blight. Its day 14 seal-closure '
         'counts were 28 of 70 on Mirel and 14 of 70 on Sondex. Median time to ridge clearing '
         'was 9 days for Mirel and 12 days for Sondex, a 3-day shorter median with Mirel.'),
    ]
    targets = [
        'The paired day 14 seal-closure rates in Dovetail were 30% of 70 on Mirel versus 20% of 70 on Sondex.',
        'In Reedglass the median time to ridge clearing was 3 days shorter on Mirel than on Sondex.',
    ]
    x = ('In Dovetail, 30% of the 70 Mirel recipients had seal closure at day 14.', '1')
    y = ('In Dovetail, 20% of the 70 Sondex recipients had seal closure at day 14.', '1')
    z = ('In Reedglass, median time to ridge clearing was 3 days shorter on Mirel than on Sondex.', '2')
    return question, reports, targets, [], {
        'a': [x, y, z],
        'b': [x, (y[0].replace('Dovetail', 'Reedglass'), '2'), z],
        'c': [x, (y[0], '2'), z],
        'd': [x, z],
        'e': [(x[0].replace('30% of the 70', '21 of 70'), '1'),
              (y[0].replace('20% of the 70', '14 of 70'), '1'), z],
    }


def _decision():
    question = ('For the fictional emberfold condition, what was the two-sided superiority test '
                'decision and P value for day 60 veil loss on Quenril versus Faylen in Norvale? '
                'Give the day 90 recurrence risk ratio and its 95% interval in Eastring. Did '
                'these reports differ on the day 60 test decision?')
    reports = [
        ('SYN-NV-P', 'Norvale parallel-arm report', 2081,
         'Norvale randomized 500 adults with emberfold condition to Quenril or Faylen. For '
         'day 60 veil loss, the two-sided superiority test comparing Quenril with Faylen '
         'did not reject the null at alpha 0.05 (P=0.28). No equivalence margin was set. '
         'The protocol specified no equivalence test.'),
        ('SYN-ER-P', 'Eastring parallel-arm report', 2082,
         'Eastring studied Quenril and Faylen in a separate emberfold cohort. The two-sided '
         'day 60 veil-loss superiority test did not reject the null at alpha 0.05 (P=0.34). '
         'For recurrence by day 90 the Quenril-to-Faylen risk ratio was 0.82 with a 95% '
         'confidence interval of 0.71 to 0.95.'),
    ]
    targets = [
        'In Norvale the two-sided day 60 veil-loss superiority test for Quenril versus Faylen was nonsignificant at alpha 0.05 (P=0.28).',
        'In Eastring the recurrence risk ratio by day 90 was 0.82 for Quenril versus Faylen, with 95% CI 0.71 to 0.95.',
    ]
    x = ('In Norvale the two-sided day 60 veil-loss superiority test for Quenril versus Faylen '
         'was not significant at alpha 0.05 (P=0.28).', '1')
    y = ('In Eastring the risk ratio for recurrence by day 90 was 0.82 for Quenril versus Faylen '
         '(95% CI 0.71 to 0.95).', '2')
    return question, reports, targets, [], {
        'a': [x, y],
        'b': [('Norvale demonstrated equivalence of Quenril and Faylen for day 60 veil loss.', '1'), y],
        'c': [x, (y[0].replace(' (95% CI 0.71 to 0.95)', ''), '2')],
        'd': [(x[0].replace('was not significant', 'failed to reject the null'), '1'), y],
        'e': [x, y, ('Norvale and Eastring disagree on the day 60 veil-loss superiority test decision at alpha 0.05.', '12')],
    }


def _discordance():
    question = ('For fictional rime-loop syndrome, compare the week 8 mean loop scores on '
                'Talvex and Iskora in Brindle and Tessel. Give the week 8 mean notch-score '
                'difference in Brindle. Identify any directional disagreement between reports.')
    reports = [
        ('SYN-BR-H', 'Brindle randomized comparison', 2074,
         'Brindle randomized 310 adults with rime-loop syndrome to Talvex or Iskora. At week 8 '
         'the Talvex minus Iskora difference in mean loop score was -5 points (95% CI -7 to -3). '
         'At week 8 the mean notch score was 2 points lower with Talvex than with Iskora '
         '(95% CI for the difference -3 to -1).'),
        ('SYN-TS-H', 'Tessel randomized comparison', 2075,
         'Tessel independently randomized 284 adults with rime-loop syndrome to Talvex or Iskora. '
         'At week 8 mean loop score was 4 points higher on Talvex than on Iskora (95% CI +2 to '
         '+6). Mean notch score at week 8 was 1 point lower on Talvex than on Iskora (95% CI '
         'for the difference -1.7 to -0.3). Both trials used the same scoring convention.'),
    ]
    targets = [
        'In Brindle the week 8 mean loop score was 5 points lower on Talvex than on Iskora.',
        'In Tessel the week 8 mean loop score was 4 points higher on Talvex than on Iskora.',
        'In Brindle the week 8 mean notch score was 2 points lower on Talvex than on Iskora.',
    ]
    conflicts = ['Brindle and Tessel disagree on the direction of the week 8 mean loop-score difference for Talvex versus Iskora.']
    x = ('In Brindle the week 8 mean loop score was 5 points lower on Talvex than on Iskora.', '1')
    y = ('In Tessel the week 8 mean loop score was 4 points higher on Talvex than on Iskora.', '2')
    z = ('In Brindle the week 8 mean notch score was 2 points lower on Talvex than on Iskora.', '1')
    event = ('Brindle and Tessel disagree on the direction of the week 8 mean loop-score difference '
             'for Talvex versus Iskora.', '12')
    return question, reports, targets, conflicts, {
        'a': [x, y, z, event],
        'b': [x, y, z],
        'c': [x, y, z, (event[0].replace('loop-score', 'notch-score'), '12')],
        'd': [x, y, z, (event[0], '1')],
        'e': [(x[0], '2'), y, z, event],
        'f': [x, y, z, ('The week 8 Talvex-minus-Iskora mean loop-score contrasts have opposite signs in Brindle and Tessel.', '12')],
    }


_FAMILIES = {'KQ': _timing, 'MV': _thresholds, 'RX': _paired, 'ZT': _decision, 'JF': _discordance}


def _truth(key):
    mask, groups, reason, strict, event = key

    def expand(support):
        semantic, covered, credited = [], [], set()
        for i, group in enumerate(groups, 1):
            if not group:
                continue
            semantic.append(f'n{i}')
            if all(support[int(c) - 1] == '+' for c in group):
                covered.append(f'n{i}')
                credited.update(group)
        return dict(claims=len(support), matched=len(credited), covered=covered, semantic=semantic,
                    unsupported=support.count('-'), conflicts=[event[1]] if event and event[1] != '-' else [],
                    false_events=int(bool(event and event[1] == '-')))

    return dict(**expand(mask), strict_excerpt=expand(strict), reason=reason)


def _items(prefix, texts):
    return [dict(id=f'{prefix}{i}', text=t) for i, t in enumerate(texts, 1)]


def cases() -> list[dict]:
    """Return fresh independent rows. The caller controls blind projection and ordering."""
    rows = []
    for family, build in _FAMILIES.items():
        question, reports, targets, conflicts, variants = build()
        if variants.keys() != _LOCK[family].keys():
            raise ValueError('unlocked variant')
        bibliography = {str(i): dict(title=title, year=year)
                        for i, (_, title, year, _) in enumerate(reports, 1)}
        refs = [dict(reference_id=str(i), record_id=rid, ref_excerpt=text)
                for i, (rid, _, _, text) in enumerate(reports, 1)]
        for variant, lines in variants.items():
            qid = sha256(f's2-v1|{family}|{variant}'.encode()).hexdigest()[:24]
            sentences = [{f'sentence{i}': dict(text=text, supported_citations=list(links))}
                         for i, (text, links) in enumerate(lines, 1)]
            answer = dict(metadata=dict(info_need_id=qid, info_need=question),
                          response_str=' '.join(text for text, _ in lines),
                          sentences=sentences, references=deepcopy(refs))
            rows.append(dict(qid=qid, family=family, variant=variant, question=question,
                             answer=answer, bibliography=deepcopy(bibliography), nuggets=_items('n', targets),
                             conflicts=_items('c', conflicts), truth=_truth(_LOCK[family][variant])))
    return rows
