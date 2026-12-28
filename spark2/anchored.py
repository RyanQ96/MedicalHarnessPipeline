"""T4 comparison policy. Reuse the compact T1 schemas and verification engine."""
import re

from . import throughput as fast

PLAN_INSTRUCTION = fast.PLAN_INSTRUCTION.replace('Return JSON only.', '''For comparisons, use facet need as a compact result key: report or population, intervention vs reference, endpoint and requested test/time. Separate independent reports from arms within a trial and from subgroups within an analysis. Distinguish primary results, follow-up/secondary analyses and review questions. Specify the requested cross-report contrast by endpoint (direction, statistical support or noninferiority as asked). Search for each missing side by content. Guessed names and expansions are search aids only. Return JSON only.''')

READ_INSTRUCTION = fast.READ_INSTRUCTION.replace(
    'a trial name from the question only if this paper is clearly that trial\'s report (same interventions, comparator, population, design and approximate year); otherwise',
    'otherwise'
).replace('Return JSON only.', '''Bind each comparison to this report:
- Identify a secondary analysis as such in label. Distinguish an original result from a review citing a trial. Never infer a trial acronym from the question. If unprinted, distinguish the report by its own design, population and regimen in the claim.
- In evidence or context include the actual sentence IDs defining the arms (including placebo or background therapy), population and printed name as needed. Prefer one allocation/methods line that resolves shorthand in the result. Never use another trial mentioned in discussion.
- Copy named intervention spelling. Pair each value with its arm and explicitly orient estimates against the reference. Preserve endpoint-specific test, direction, uncertainty, and whether a noninferiority criterion was met, separately from superiority. Do not infer an unreported test. Return JSON only.''')

CONTRAST = '''Keep each report's own population and arm assignments. Independent populations are not subgroups. Do not merge eligibility, imply a pooled effect, or infer modification or heterogeneity from different significance alone. A neutral contrast of what each showed or failed to establish is valid. Distinguish meeting a noninferiority margin from equivalence or superiority.'''
REPORT = '''Use a printed study name only for its own report. Otherwise identify it by a distinguishing source-backed description (design, population, regimen or author/year). Copy named treatments accurately from that report. Do not turn a review or secondary analysis into a primary trial, count reports of the same trial twice or repeat a result as a review summary.'''

MAP_INSTRUCTION = fast.MAP_INSTRUCTION.replace(
    'Group cards that report the same result (agreement), and make separate points for results that differ.',
    'Plan distinct findings per report and endpoint with both arms, then a separate qualitative comparison citing each side when requested.'
).replace('Return JSON only.', f'''Match cards by report role, endpoint, analysis and directed comparison. Use the source lines only for their linked cards. Prefer primary findings and target follow-up queries to missing reports or arms. Keep useful estimates and limits in the finding points even when studies agree. {REPORT} {CONTRAST} Return JSON only.''')

WRITE_INSTRUCTION = fast.WRITE_INSTRUCTION.replace(
    'Use only the identity on the cited cards\' study label: never attach a trial name from the question to a card of a different study; if the named trial\'s own cards are absent, do not report that trial.',
    REPORT
).replace('Return JSON only.', f'''Use the linked source lines to resolve arm labels, spelling and attribution. Keep distinct quantitative results in independently citable sentences, including comparator (even placebo), direction, time and precision. Give the requested qualitative contrast once per endpoint, citing all sides separately from the numerical findings. Skip redundant review recaps even if planned. {CONTRAST} Return JSON only.''')

CHECK_INSTRUCTION = fast.CHECK_INSTRUCTION.replace('No explanations, only the JSON verdict.', f'''
Preserve supported results. Accept accurate paraphrases, clear abbreviations and unambiguous report descriptions without demanding an acronym or literal phrase. For identity fail a misattributed report or review presented as primary. For scope fail a misspelled drug, mixed populations or invented subgroup. For arms fail an unidentifiable comparator in a quantitative comparison, reversed direction or swapped values even when all numbers appear. Judge a neutral synthesis from each source supporting its own clause. {CONTRAST} No explanations, only the JSON verdict.''')

# One local substitution, never a free rewrite of a rejected synthesis.
REPAIR_INSTRUCTION = '''Fix one local defect in an otherwise supported finding. Return the exact short span "old" to replace and its replacement "new". Correct treatment spelling, clarify a comparator, narrow a qualifier, or replace an unwitnessed trial name with a distinguishing description from this paper. Never assign a new trial name, change the result, reorder arms, change numbers or infer a missing fact. If more than a local edit is needed, return two empty strings. JSON only.'''
REPAIR = dict(type='object', properties={k: dict(type='string', maxLength=80) for k in ('old', 'new')},
              required=['old', 'new'], additionalProperties=False)


def repairable(sent, issues):
    return len(sent['cards']) == 1 and len(issues) == 1 and issues[0] in ('identity', 'scope', 'arms')


def patch(text, edit):
    old, new = edit['old'].strip(), edit['new'].strip()
    if (not old or not new or text.count(old) != 1 or len(old.split()) > 6 or len(new.split()) > 10
            or len(text.replace(old, '').split()) < 3
            or max(len(old), len(new)) > 80 or re.search(r'[\[\]\n;]|\.\s|\.$', new)):
        return ''
    # Preserve ordered values and signs. Don't introduce another trial acronym.
    values = r'[+−-]?\d+(?:[.,]\d+)*%?'
    if re.findall(values, old) != re.findall(values, new):
        return ''
    if set(re.findall(r'\b[A-Z][A-Z0-9-]+\b', new)) - set(re.findall(r'\b[A-Z][A-Z0-9-]+\b', old)):
        return ''
    return text.replace(old, new)


def review(card):
    return (bool({'Review', 'Systematic Review', 'Meta-Analysis'} & set(card.get('publication_types', [])))
            or card['study'].get('design') in ('systematic review', 'narrative review', 'meta-analysis'))


def distinct(rows, cards):
    """Deduplicate only after verification. Do not suppress a unique review finding."""
    seen, covered = set(), set()
    for row in rows:
        ids = row['cards']
        if row['text'] in seen or (set(ids) <= covered and all(review(cards[c]) for c in ids)):
            continue
        seen.add(row['text'])
        covered.update(ids)
        yield row


def attach(card, pk, units):
    """Retrieve at most one methods line per arm. Overlap ranks, never vetoes."""
    def terms(text):
        return set(re.findall(r'\b[a-z][a-z0-9-]{2,}\b', text.casefold())) - {
            'the', 'and', 'arm', 'for', 'with', 'from', 'versus', 'group', 'patients', 'treatment',
            'daily', 'plus', 'therapy'}

    card['publication_types'] = pk['pub_types'][:6]
    if review(card):
        return
    study = card['study']
    arms = [terms(study.get(k, '')) for k in ('intervention_or_exposure', 'comparator')]
    if not any(arms):
        return
    used = card['evidence'] + card['context']
    mentioned = terms(card['claim'])
    candidates = []
    for uid, unit in units.items():
        section, line = unit['section'], unit['text']
        if re.search(r'background|discussion|references|introduction|related work', section, re.I):
            continue
        methods = re.search(r'method|design|intervention|allocation|treatment', section, re.I)
        allocation = re.search(r'\b(?:randomi[sz]\w*|assigned|allocated|received)\b', line, re.I)
        if not methods and (not allocation or re.search(r'result|conclusion', section, re.I)):
            continue
        words = terms(line)
        sides = {i for i, a in enumerate(arms) if a & words}
        if not sides:
            continue
        score = (len(sides), bool(allocation), len(words & mentioned), uid in used, bool(methods), -len(line))
        candidates.append((score, uid, sides))
    covered = set()
    for _, uid, sides in sorted(candidates, reverse=True):
        if sides <= covered:
            continue
        covered.update(sides)
        if uid not in used:
            card['context'].append(uid)
        card.setdefault('arm_sources', {})[uid] = units[uid]['text']
