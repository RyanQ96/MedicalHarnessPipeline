"""Study and arm evidence for the opt-in bound_throughput path."""
import re
from copy import deepcopy
from difflib import get_close_matches

from . import pipeline as p
from . import prompts
from . import throughput as t


PLAN_INSTRUCTION = t.PLAN_INSTRUCTION.replace(
    'write what you know it is (interventions, comparator, population, design, approximate year) so it can be searched by content words;',
    '''make one separate entry per study. Keep entity literal, including distinguishing suffixes, or use the question's description for an unnamed study. In expansion put the distinguishing methods (arms in source order if known, population, design, setting) for searching even when titles omit acronyms. Separate stated clues from guesses, never identify a study by its effect estimate;'''
).replace('year: the publication year', 'year: per study, never a recruitment or follow-up date. Use the publication year')

READ = deepcopy(t.READ)
_study = READ['properties']['study']
# Select the source before committing to a label during constrained decoding.
_study['properties'] = {
    'role': {'type': 'string', 'enum': ['primary', 'secondary', 'synthesis', 'other']},
    'witness': {'type': 'array', 'maxItems': 3, 'items': {'type': 'string'}},
    **_study['properties'],
}
_study['required'] = list(_study['properties'])
READ_INSTRUCTION = t.READ_INSTRUCTION[:t.READ_INSTRUCTION.index('- study:')] + """- study: role of THIS report (primary, secondary analysis, synthesis including reviews, or other), design and brief PICO. Copy intervention and comparator names exactly. For a synthesis keep individual trials and arms in their own findings.
  * witness: up to three sentence IDs once per paper for its own study identity (methods or registration, especially when absent from title), allocation, population and comparator. Use [] if none. Do not repeat these IDs in context.
  * label: ONLY the exact study name this report identifies as its own in title or witness, else "". Compare all targets using report year, design, population and both arms. Reject ambiguous matches, previous studies and background mentions. A question, search clue or similar result never establishes identity. If unnamed, describe the study by its actual methods. Keep a secondary report distinct from its parent.
""" + t.READ_INSTRUCTION[t.READ_INSTRUCTION.index('- findings:'):]

MAP_INSTRUCTION = t.MAP_INSTRUCTION.replace('Return JSON only.', """Resolve each requested study separately by its paper header and verbatim witness lines. Match publication year and distinguishing methods, never a similar effect. A card claim cannot supply a missing trial name. Keep a uniquely described report by its own description even without a printed name. Mark unresolved identities partial and use missing/followup_queries for targeted primary reports. Build a single comparison from the direct results on both sides. A review repeating those results is neither an independent vote nor another key point. Preserve distinct requested facts and any genuine additional synthesis. Return JSON only.""")
WRITE_INSTRUCTION = t.WRITE_INSTRUCTION.replace('Return JSON only.', """Treat the plan as routing, not evidence. Bind each result to its own paper's printed name and arms. Copy named treatments letter for letter from that paper. Without a printed trial name use the report year and distinguishing methods, never infer a name from the question. Give the comparison once with both primary sources. Fold duplicate review summaries into that point without citing repetition. Keep every distinct supported fact, including unique review evidence, with its own citations. Return JSON only.""")

# Only short surface forms for literal comparison. The six axes still check
# attribution, direction, scope and all other scientific conditions.
CHECK = deepcopy(t.CHECK)
CHECK['properties']['names'] = {
    'type': 'array', 'items': {'type': 'array', 'items': {'type': 'string'}}}
CHECK['required'].append('names')
CHECK_INSTRUCTION = t.CHECK_INSTRUCTION.replace('No explanations, only the JSON verdict.', """names: one inner list per Paper block, in order. For the result attributed to each paper, copy the study name, publication year and named interventions/comparators exactly as written IN THE STATEMENT, even if misspelled. Omit generic terms, doses and unasserted details. For one paper with no such terms return [[]].
Check each result within its own source block. A study name requires title or excerpt evidence identifying that study, not a background mention. Distinguish publication year from enrollment dates and secondary analyses from primary reports. Fail arms for an unprinted name, spelling change, unsupported alias or a name borrowed from another source. A review cannot authenticate an unnamed primary report. No explanations, only JSON.""")
REPAIR_INSTRUCTION = t.REPAIR_INSTRUCTION.replace('Output only JSON.', """For name errors copy the exact spelling only if the same paper unambiguously identifies the same intervention or trial. For an unnamed report use its supported description and publication year. Keep both arms, direction and all supported facts. Never use another source's study name to label this result. Output only JSON.""")


def targets(plan):
    rows = [f"{e['entity']} | report year {e.get('year') or '?'} | {e['expansion']}"
            for e in plan.get('entity_expansions', []) if e.get('named_study')]
    return '\n\nStudy search clues only (may be wrong):\n' + '\n'.join(rows) if rows else ''


def _names(plan):
    raw = (e['entity'] for e in plan.get('entity_expansions', []) if e.get('named_study'))
    return {p._core_name(name) for name in raw if p._name_shaped(name)} - {''}


def _printed(name, text):
    # Retain acronym case and numbered siblings. Do not accept a prefix
    # of a longer hyphenated identifier as a study name.
    words = re.findall(r'\w+', name)
    if not words:
        return False
    pattern = r'[^\w]+'.join(map(re.escape, words))
    return bool(re.search(r'(?<![\w-])' + pattern + r'(?![\w-])', text))


def bind(study, pk, plan):
    """Select whole original units once. Never turn a search hypothesis into a source."""
    s = dict(study)
    title = pk.get('title') or ''
    units = [u for u in pk['units'] if not re.search(
        r'background|introduction|discussion|references', u.get('section', ''), re.I)]
    selected = [u for u in units if u['id'] in s.get('witness', [])]
    label = p._core_name(s.get('label') or '')
    candidates = _names(plan) | ({label} if label else set())
    # Even when the reader omitted the registry line, a unique printed
    # identity can be recovered without linking papers by estimates.
    registry = [u for u in units if re.search(r'registration', u.get('section', ''), re.I)
                or re.search(r'clinicaltrials\.gov|trial registration|\bNCT\d{8}\b', u['text'], re.I)]
    methods = [u for u in units if re.search(r'method|allocation|study design', u.get('section', ''), re.I)]
    hits = []
    if ('review' in s['design'] or s['design'] in ('meta-analysis', 'guideline/statement')
            or set(pk.get('pub_types', [])) & {'Review', 'Systematic Review', 'Meta-Analysis'}):
        s['role'] = 'synthesis'
    if s['role'] != 'synthesis':
        for name in candidates:
            if _printed(name, title):
                hits.append((name, None))
                continue
            match = next((u for u in registry + selected + methods if _printed(name, u['text'])), None)
            if match:
                hits.append((name, match))
    # A methods mention alone may describe another study's eligibility criteria.
    # Only restore an omitted label from a title or registration line.
    name, unit = hits[0] if len(hits) == 1 else ('', None)
    if name and (name == label or unit is None or unit in registry):
        if unit and unit not in selected:
            selected.append(unit)
        s['label'] = name
    else:
        author = next((a.split()[0] for a in pk.get('authors', [])[:3] if p._person_author(a)), '')
        s['label'] = ' '.join(filter(None, [author, str(pk.get('year') or ''), s['design']]))
    # Prefer a single explicit allocation line when the reader omitted it.
    # Never infer a missing comparator or copy a secondary result across studies.
    arms = [s.get(k, '').strip() for k in ('intervention_or_exposure', 'comparator')]
    if s['role'] != 'synthesis' and all(arms):
        for u in methods:
            if all(_literal(arm, u['text']) for arm in arms):
                if u not in selected:
                    selected.append(u)
                break
    s['witness'] = [u['id'] for u in selected]
    return s


def write_schema(cards):
    schema = deepcopy(prompts.WRITE_SCHEMA)
    schema['properties']['sentences']['items']['properties']['cards']['items']['enum'] = [c['id'] for c in cards]
    return schema


def _literal(term, line):
    return re.search(r'(?<!\w)' + re.escape(term) + r'(?!\w)', line, re.I)


def _suspect_spelling(text, arms, sources):
    """Catch even an omitted near-copy of a long arm token. Never auto-correct it."""
    def words(line):
        return set(re.findall(r'\b[a-z]{6,}\b', line.lower()))

    printed = words(' '.join(sources))
    known = words(' '.join(arms)) & printed
    return any(get_close_matches(w, known, n=1, cutoff=0.87) for w in words(text) - printed)


def issues(vote, text, sent, cards, packets, plan, extra):
    """Bind each asserted surface form to one of the actual ordered citation blocks."""
    if not isinstance(vote, dict):
        raise ValueError('invalid verdict')
    vote = vote.copy()
    names = vote.pop('names')
    bad = t._issues(vote)
    groups = {}
    for cid in sent['cards']:
        c = cards[cid]
        groups.setdefault(c['paper_key'], []).append(c)
    if not isinstance(names, list) or len(names) != len(groups):
        raise ValueError('missing paper bindings')
    targets = _names(plan)
    bound, arms, delivered = set(), [], []
    for (key, group), terms in zip(groups.items(), names):
        if not isinstance(terms, list) or any(not isinstance(n, str) or not n.strip() for n in terms):
            raise ValueError('invalid name list')
        pk = packets[key]
        study = group[0]['study']
        evidence = {sid for c in group for sid in c['evidence']}
        ids = evidence | {sid for c in group for sid in c['context']} | set(extra.get(key, []))
        sources = [pk.get('title') or ''] + [u['text'] for u in pk['units'] if u['id'] in ids]
        delivered.extend(sources)
        arms.extend([study['intervention_or_exposure'], study['comparator']])
        if study['role'] == 'synthesis':
            # A review can describe a trial only in the result it cites.
            lines = [u['text'] for u in pk['units'] if u['id'] in evidence]
            own = {n for n in targets if any(_printed(n, line) for line in lines)}
        else:
            own = {study['label']} if any(_printed(study['label'], line) for line in sources) else set()
            for name in own & targets:
                match = re.search(re.escape(name) + r'\s*\(((?:19|20)\d{2})\)', text)
                if match and match[1] != str(pk.get('year')):
                    bad.append('identity')
        bound.update(own)
        for term in terms:
            if re.fullmatch(r'(?:19|20)\d\d', term):
                if term not in text or term != str(pk.get('year')):
                    bad.append('identity')
            elif term in targets and term not in own:
                bad.append('identity')
            elif not _literal(term, text) or not any(_literal(term, line) for line in sources):
                bad.append('arms' if term not in targets else 'identity')
    if any(_printed(n, text) for n in targets - bound):
        bad.append('identity')
    if _suspect_spelling(text, arms, delivered):
        bad.append('arms')
    return list(dict.fromkeys(bad))
