"""Optional article-local locating context. A lexical address never proves a claim."""
from hashlib import sha256
import json
import re
import unicodedata

from . import corpus, export


_JOIN = ' ... '
_LIMIT = 420
_WORD = re.compile(r"[^\W_]+(?:[-'’][^\W_]+)*")
_END = re.compile(r"""[.!?]["'”’\])]*$""")
_BREAK = re.compile(r"""[.!?]["'”’\])]*\s+""")
_HEADER = re.compile(r'^(?:methods?|design|setting|participants?|population|interventions?|'
                     r'(?:primary |main )?(?:outcome measures?|outcomes?|endpoints?)):\s+', re.I)
# Current-report roles only. A background name, result discussion or title is insufficient.
_ROLE = re.compile(
    r'^(?:we (?:conducted|performed|enrolled|recruited|included|studied|assessed|compared|'
    r'tested|defined|measured|evaluated|assigned|randomi[sz]ed)|'
    r'(?:the |our )?(?:primary |main )?(?:outcome|endpoint|intervention|population) '
    r'(?:was|is|included)|this (?:study|trial|analysis) (?:enrolled|included|compared|evaluated))\b|'
    r'\b(?:were (?:randomly )?(?:assigned|enrolled|randomi[sz]ed|recruited)|'
    r'we (?:randomly )?(?:assigned|randomi[sz]ed|enrolled|recruited))\b', re.I)
_CAUTION = re.compile(
    r'\b(?:another|other|different|previous\w*|prior|earlier|elsewhere|subgroups?|subsets?|'
    r'secondary|post[- ]hoc|pooled|extension|follow[- ]up|historical|external|background|'
    r'trials|studies|fund\w*|sponsor\w*|disclos\w*|conflicts?|interest|competing|'
    r'not|no|never|without|except|only|excluded?|unlike|whereas|but|rather|'
    r'conclusions?|results?|increased?|decreased?|reduced?|significant\w*)\b', re.I)
# Function words and study-design vocabulary cannot identify or bridge an observation.
_NEUTRAL = frozenset("""
a an the these those their that this they them its his her ours who whom which where when
and or with from into under over per out versus than for among across after before between
during until through using all both each most total were was are has have had been being
can could did does will would should our there here also study trial
higher lower greater fewer smaller larger better worse more less similar common general
observed reported overall data additional same relative absolute clinical standard
report analysis group groups arm arms population patients patient participant participants
subjects individuals intervention comparator control placebo outcome outcomes endpoint endpoints
primary main measures measure events event number rate rates risk difference change effect
design randomized randomised random randomly assigned enrolled recruited included measured
conducted performed studied assessed compared tested defined evaluated methods method setting
""".split())


# Scope words are never positive signals, nor are they neutral filler when new.
_SCOPE = frozenset('''one two three four five six seven eight nine ten first second year years
month months week weeks day days time period baseline end all only both before after during
until between through without'''.split())


def _hash(text):
    return sha256(text.encode('utf-8')).hexdigest()


def _row_hash(row):
    return _hash(json.dumps(row, ensure_ascii=False, separators=(',', ':'), allow_nan=False))


def _norm(text):
    return ' '.join(unicodedata.normalize('NFKC', text).casefold().split())


def _words(text):
    return {word.casefold() for word in _WORD.findall(text)}


def _informative(word):
    return len(word) >= 3 and word.replace('-', '').isalpha() and word not in _NEUTRAL and word not in _SCOPE


def _complete(text):
    if (not _END.search(text) or '...' in text or '…' in text
            or any(unicodedata.category(c).startswith('C') or c in '\u2028\u2029' for c in text)):
        return False
    for match in _BREAK.finditer(text):
        end = text[:match.start()+1]
        if not end.endswith(corpus._ABBR) and not re.search(r'(?:^|\s)[A-Z]\.$', end):
            return False
    return True


def _signal(line, claim, cited, exposed):
    """One literal phrase plus independent local overlap. No cross-sentence word union."""
    words = list(_WORD.finditer(line))
    keys = [m.group().casefold() for m in words]
    content = {w for w in keys if _informative(w)}
    novel = content - exposed
    anchor = content & cited & _words(claim)
    if not novel or not anchor:
        return None
    # Require one identifiable phrase to cover all new content, not a bag of hits.
    # Match whole words, retaining letter case for a distinctive name.
    hits = [i for i, w in enumerate(keys) if w in novel]
    start, end = hits[0], hits[-1]
    # A fragment of a different proper name is not the requested identity.
    while start and words[start-1].group()[0].isupper() and keys[start-1] in content:
        start -= 1
    while end+1 < len(keys) and words[end+1].group()[0].isupper() and keys[end+1] in content:
        end += 1
    options = [(start, end)]
    if start:
        options.append((start-1, end))
    if end+1 < len(words):
        options.append((start, end+1))
    for i, j in options:
        phrase = line[words[i].start():words[j].end()]
        if re.search(r'[^\w\s’\x27-]', phrase):
            continue
        terms = {w for w in keys[i:j+1] if _informative(w)}
        name = words[start].group()
        named = (len(novel) == 1 and name[0].isupper() and
                 (name.isupper() or (start > 0 and len(name) >= 4)))
        if not named and len(terms) < 2:
            continue
        flags = 0 if any(words[k].group()[0].isupper() for k in range(i, j+1)
                         if keys[k] in content) else re.I
        if re.search(r"(?<![\w'’-])" + re.escape(phrase) + r"(?![\w'’-])", claim, flags):
            return phrase
    return None


def _reason(line, abstract, spans, sid, key):
    if abstract.find(line) != abstract.rfind(line):
        return 'repeated_sentence'
    if sid in spans and not _same(spans[sid], sid, key, 'abstract', 'Abstract', line):
        return 'address_mismatch'
    if not _complete(line):
        return 'incomplete'
    if len(_JOIN + line) > _LIMIT:
        return 'too_long'
    return None


def _same(sp, sid, key, view, section, text):
    return (isinstance(sp, dict) and sp.get('id') == sid and sp.get('key') == key
            and sp.get('view') == view and sp.get('section') == section and sp.get('text') == text)


def _unmatched_name(linked, line, claim):
    """An existing competing proper name cannot be explained by a shared generic object."""
    common = _words(line) | _words(claim)
    for original in linked:
        tokens = _WORD.findall(original)
        for j, word in enumerate(tokens):
            if not word[0].isupper() or not _informative(word.casefold()):
                continue
            if (j or (len(tokens) > 1 and tokens[1][0].isupper())) and word.casefold() not in common:
                # Section labels such as RESULTS: are not names.
                if not original.startswith(word + ':'):
                    return True
    return False


def _competing(lines, sid, phrase, claim, cited, exposed):
    # Another mention can be a different population even within the same article.
    # Do not use that other sentence to create or strengthen a match.
    anchor = _words(claim) & cited & _words(lines[sid])
    for other, text in lines.items():
        if other == sid:
            continue
        if _norm(phrase) in _norm(text):
            return True
        body = _HEADER.sub('', text, count=1)
        if _ROLE.search(body):
            terms = {w for w in _words(body) if _informative(w)}
            if terms & anchor and terms - exposed - _words(claim):
                return True
    return False


def _inspect(state, key, ref, positions, entry):
    doc = state.docs[key]
    abstract = doc.get('abstract') or ''
    if doc.get('key') != key or doc.get('pmid') != key or not abstract.strip():
        return 'no_abstract_or_identity'
    lines = {f'{key}#a{i}': line for i, line in enumerate(corpus.sentences(abstract))}
    old = ref['ref_excerpt']
    exposed = _words(_norm(old)) | _words(_norm(export.citation(doc)))
    claims = []
    for pos in positions:
        row = state.answer[pos-1]
        own = []
        for sid in row['spans']:
            sp = state.spans[sid]
            if sp['key'] != key:
                continue
            if sid == f'{key}#t' and _same(sp, sid, key, 'title', 'Title', doc.get('title')):
                continue
            if sid not in lines or not _same(sp, sid, key, 'abstract', 'Abstract', lines[sid]):
                return 'unverified_original_address'
            own.append(lines[sid])
        if own and all(state.spans[s]['key'] == key for s in row['spans']):
            claims.append((pos, row['text'], _words(' '.join(own)), own))
    if not claims:
        return 'no_single_report_anchor'

    candidates = []
    for sid, line in lines.items():
        if _norm(line) in _norm(old):
            continue
        body = _HEADER.sub('', line, count=1)
        if not _ROLE.search(body):
            continue
        for pos, claim, cited, linked in claims:
            phrase = _signal(body, claim, cited, exposed)
            if phrase:
                candidates.append((sid, line, pos, phrase, claim, cited, linked))
                break
    entry['candidate_count'] = len(candidates)
    if len(candidates) != 1:
        return 'ambiguous' if candidates else 'no_unique_locator'
    sid, line, pos, phrase, claim, cited, linked = candidates[0]
    reason = _reason(line, abstract, state.spans, sid, key)
    if reason:
        return reason
    if _CAUTION.search(line) or ';' in line or ':' in _HEADER.sub('', line, count=1):
        return 'scope_or_conflict'
    start = abstract.index(line)
    # corpus.sentences strips the section header from later sentences in a block.
    block = abstract[abstract.rfind('\n', 0, start)+1:].lstrip()
    if re.match(r'^[^.!?:\n]{1,80}:', block) and not _HEADER.match(block):
        return 'other_section'
    if _unmatched_name(linked, line, claim) or _competing(lines, sid, phrase, claim, cited, exposed):
        return 'competing_context'
    unknown = _words(_HEADER.sub('', line, count=1)) - _words(claim) - cited
    if unknown & _SCOPE or any(_informative(w) or any(c.isdigit() for c in w) for w in unknown):
        return 'unexplained_detail'
    addition = _JOIN + line
    ref['ref_excerpt'] = old + addition
    entry.update(status='appended', sid=sid, start=start, end=start+len(line),
                 phrase=phrase, position=pos, added_chars=len(addition))
    return 'literal_locator'


def render_context(state, team_id, submission_id):
    """Return the normal ordered export and a separate locator ledger. Never modify State."""
    row = export.render(state, team_id, submission_id)
    ledger = dict(version='J1', base_sha256=_row_hash(row), changed=0, added_chars=0, references=[])
    positions = {}
    for pos, claim in enumerate(state.answer, 1):
        for key in dict.fromkeys(state.spans[sid]['key'] for sid in claim['spans']):
            positions.setdefault(key, []).append(pos)
    for (key, used), ref in zip(positions.items(), row['references'], strict=True):
        entry = dict(reference_id=ref['reference_id'], record_id=ref['record_id'], key=key,
                     status='unchanged', positions=used, candidate_count=0, sid=None, start=None,
                     end=None, phrase=None, position=None, added_chars=0,
                     old_sha256=_hash(ref['ref_excerpt']))
        entry['reason'] = _inspect(state, key, ref, used, entry)
        entry['new_sha256'] = _hash(ref['ref_excerpt'])
        ledger['references'].append(entry)
        ledger['changed'] += int(entry['status'] == 'appended')
        ledger['added_chars'] += entry['added_chars']
    ledger['row_sha256'] = _row_hash(row)
    return row, ledger
