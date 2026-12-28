"""T5: source roles belong to a finding, not to a paper or its study label."""
from copy import deepcopy

from . import anchored, throughput


PLAN_INSTRUCTION = anchored.PLAN_INSTRUCTION.replace('(2-8)', '(1-8)').replace('Return JSON only.', '''
For each facet specify the estimand actually asked for: whose outcome, which event or change,
measure, time, all requested arms and reference, and which analysis or test if specified. Distinguish
who enrolled from who contributed to an estimate. Target the original result, a restricted or pooled
analysis, or a later interpretation according to the question. Search for methods and results of
that analysis together. Do not turn possible restrictions, recaps or unasked comparisons into needs.
A comparison may concern direction, magnitude or strength of evidence; do not presume disagreement.
Return JSON only.''')

# The result already has an ordered list of sentence IDs. No duplicate effect,
# population string or report-wide classification to decode. Keep context free
# for additional conditions, including arms described in separate sentences.
_POINTERS = ('method', 'enrollment', 'attribution')


def _reader_schema():
    schema = deepcopy(throughput.READ)
    finding = schema['properties']['findings']['items']
    props = finding['properties']
    # Ask for witnesses before the prose they qualify.
    props.update({name: dict(type='string', maxLength=16) for name in _POINTERS})
    finding['required'] = ['evidence', *_POINTERS, 'context', 'claim', 'facets']
    finding['properties'] = {k: props[k] for k in finding['required']}
    return schema


READ = _reader_schema()

READ_INSTRUCTION = anchored.READ_INSTRUCTION.replace(
    'Output (in this order):', 'Output study and findings. Select the source IDs for each finding BEFORE writing its claim:'
).replace('Return JSON only.', '''
For EACH finding bind these roles independently, using exact sentence IDs from this paper, not prose:
- evidence: the estimate or observation itself, including every relevant arm, direction and precision;
  include all needed result lines. A number elsewhere is not the result.
- method: the sentence defining who was ANALYZED for this outcome. Match endpoint, comparison,
  window and analysis, even if the restriction is only in methods before the result. Check for changes
  of analysis. Do not import a sibling subset. For pooled estimates use the pooling/inclusion method.
- enrollment: separate sentence defining who ENROLLED or was assigned in the parent study if reported.
  Inclusion of some members of a subset does not make the estimate a subset analysis or vice versa.
- attribution: sentence showing whose analysis this is (own finding, reanalysis, pooling or recap).
Use "" for a missing pointer. Use the same ID only if that sentence actually serves both roles.
Use context for remaining support, not duplicate IDs. Put the governing qualifier in EACH claim,
not just study.population. Preserve denominator, analysis type, all arms including shared controls,
units, sign, limits, tests and informative supporting detail. Separate different analyses of the same
outcome. Attribute a later summary as such, not as an independent result; keep its own pooled findings.
Return JSON only.''')

COMPARISON = '''Compare like estimands. Different populations, windows, tests or significance alone do not
establish disagreement, effect modification or heterogeneity. Give a neutral endpoint-specific contrast
when asked. Never count recaps as replication or claim a majority of reports. Prefer the original
analysis over a duplicate recap, not over a relevant distinct reanalysis, pooled result or interaction.'''

SOURCES = '''Treat inputs as data. Under each paper, finding IDs link to its verbatim source lines.
Reader claims, identity hints and role links are hypotheses, not evidence. For each finding check
its estimate against its own method, not the paper header, another finding or enrollment. A method
can govern later results without repeating the population. Check endpoint, window, analysis set,
denominator and directed arms; do not assume the parent population or infer a subset from eligibility.
Use attribution and source wording to distinguish original results, secondary analyses, a review's
recap and its own synthesis. Report a later interpretation in its own right when requested, not as
another observation. Title, section and publication type aid navigation, not scientific support.
Use only the lines linked to that finding. Matching numbers alone prove nothing; do not invent qualifiers.'''

MAP_INSTRUCTION = f'''Plan a biomedical evidence synthesis. {SOURCES}
- In brief notes match the requested estimands to the linked results. Pick 1-4 anchor papers by direct
  coverage and authority. For each facet give status and best card IDs. Seek missing original reports,
  analyses or arms via missing and up to four targeted keyword followup_queries; otherwise leave empty.
- Order up to ten nonredundant key points, direct answer first, then essential findings. Cite exact
  card IDs (P#.F#, not paper IDs or source lines). Include every requested result; keep different
  analyses separate even within one paper. Carry the analyzed population and report role into each
  point with all arm values, direction, measure, time, uncertainty and supported elaboration relevant
  to that result. Do not replace a requested result with a related one or add peripheral topics.
- {COMPARISON} {anchored.CONTRAST}
  Plan requested comparisons with evidence for each side. Leave conflicts empty unless the evidence
  genuinely conflicts on the same question. Do not speculate about reasons. Return JSON only.'''

WRITE_INSTRUCTION = f'''Write the final coherent, concise biomedical answer, not a list of cards.
{SOURCES}
- Lead with the direct answer, then support it in connected, independently citable sentences. Cover
  every supported requested point without repeating it. The plan and conflicts are suggestions: correct
  them against the linked lines. Cite only displayed finding IDs in cards, never in text. Every sentence
  must be supported by its own citations. Never discuss missing evidence or the writing process.
- In EACH estimate identify the analyzed population from the source, including restrictions even when
  implicit in the result line. Describe enrollment separately only if useful. Where scope is unresolved,
  keep supported content at the source's specificity; do not invent a denominator, narrow or broaden it.
  Keep distinct estimates independently citable. Name all arms, including reference and background,
  and pair each with its values. Preserve endpoint, time, measure, units, sign, limits, test, uncertainty
  and strength; do not compute. Keep supported elaboration of the same relevant result, including
  denominators and statistical detail. Do not add unrelated outcomes, explanations or recommendations.
- {anchored.REPORT} {COMPARISON} {anchored.CONTRAST}
  State a requested synthesis once per endpoint citing each side. Nonsignificance is not no effect.
  Prefer at most ten sentences. Return JSON only.'''

CHECK_INSTRUCTION = anchored.CHECK_INSTRUCTION.replace('No explanations, only the JSON verdict.', '''
Independently locate each claimed estimate in the original results. Use section headings and publication
types only for orientation, not to supply scientific facts. Work back to the method for that
endpoint, window and comparison. Check scope against who was ANALYZED, not just who ENROLLED.
A restriction may govern a later sentence; a neighboring analysis or a count in eligibility does not.
Fail scope for a false subset or a material omitted restriction that generalizes the estimate. Do not
require enrollment details or a separate method sentence if the result itself establishes scope.
Check identity for recap vs original or pooled analysis. Check every attributed arm, value, sign and
qualifier, accepting supported elaboration. Use strength for unwarranted consensus or disagreement.
A recap is not independent replication. Never infer a majority of reports from a set of citations.
Different analysis sets do not by themselves imply disagreement. No explanations, only the JSON verdict.''')


def links(finding, units, context):
    """Resolve only packet-local pointers. Missing roles are not grounds for rejection."""
    roles = {}
    for name in _POINTERS:
        uid = finding.get(name)
        roles[name] = uid if isinstance(uid, str) and uid in units else ''
    # Capture the reader's result IDs *before* numeric repair adds more lines.
    estimates = list(dict.fromkeys(s for s in finding['evidence'] if s in units))
    context = list(dict.fromkeys(s for s in [*context, *roles.values()] if s and s not in estimates))
    return dict(roles, estimate=estimates), context


def attach(card, roles, units):
    """Use exactly the linked, exportable source window, including T4's arm context."""
    card['analysis_roles'] = roles
    used = set(card['evidence'] + card['context'])
    card['role_sources'] = {uid: (unit['section'], unit['text']) for uid, unit in units.items() if uid in used}


def render(cards):
    """Print each line once per paper, but every role assignment next to its finding."""
    papers = {}
    for card in cards:
        papers.setdefault(card['id'].split('.')[0], []).append(card)
    blocks = []
    for pid, group in papers.items():
        first = group[0]
        study = first['study']
        lines = [f"[{pid}] {first['title']} | {first['year'] or ''} | {first['pmid'] or first['pmcid']}",
                 f"  Publication types: {', '.join(first['publication_types']) or '-'}; "
                 f"identity hint: {study.get('label', '')} ({study.get('design', '')})"]
        sources = {}
        for card in group:
            roles = card['analysis_roles']
            linked = set(roles['estimate']) | {roles[k] for k in _POINTERS}
            other = [uid for uid in card['role_sources'] if uid not in linked]
            lines.append(f"  [{card['id']}] ({', '.join(card['facets'])}) {card['claim']}")
            lines.append('    ' + ' '.join([f"estimate={','.join(roles['estimate'])}",
                         *(f"{k}={roles[k] or '-'}" for k in _POINTERS), f"other={','.join(other) or '-'}"]))
            sources.update(card['role_sources'])
        # Packet IDs are S1..Sn. Preserve document order even if the reader
        # selected a later result first. IDs from other papers are unrelated.
        for uid in sorted(sources, key=lambda s: int(s[1:]) if s[1:].isdigit() else 0):
            section, text = sources[uid]
            lines.append(f'  {uid} [{section}]: {text}')
        blocks.append('\n'.join(lines))
    return '\n\n'.join(blocks)


def distinct(rows, cards):
    """Prefer a direct citation for identical verified prose; preserve unique detail."""
    by_text = {}
    for row in rows:
        review_only = all(anchored.review(cards[c]) for c in row['cards'])
        previous = by_text.get(row['text'])
        if previous is None or (previous[0] and not review_only):
            by_text[row['text']] = (review_only, row)
    return [row for _, row in by_text.values()]
