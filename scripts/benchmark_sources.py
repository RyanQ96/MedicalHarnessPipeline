"""Offline provenance checks for existing gold. No answer, retrieval or entailment evaluation."""
import argparse
import csv
from collections import Counter
from contextlib import contextmanager
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from medharness.corpus import norm, sentences

ABSTRACT = re.compile(r"([1-9][0-9]*)#a([0-9]+)")
PASSAGE = re.compile(r"(PMC[0-9]+):([0-9]+)\.s([0-9]+)")


def digest(text):
    return sha256(text.encode('utf-8')).hexdigest()


@contextmanager
def open_sources(index, scratch):
    """Keep even Tantivy's metadata locks in scratch. Never open a writer."""
    import tantivy

    with TemporaryDirectory(dir=scratch) as tmp:
        readers = {}
        for name, field in [('pubmed', 'pmid'), ('pmc', 'pid')]:
            src, local = index.resolve() / name, Path(tmp) / name
            local.mkdir()
            shutil.copyfile(src / 'meta.json', local / 'meta.json')
            for segment in src.iterdir():
                if segment.suffix in {'.term', '.idx', '.pos', '.fast', '.store', '.fieldnorm'}:
                    (local / segment.name).symlink_to(segment)
            db = tantivy.Index.open(str(local))
            readers[field] = (db.schema, db.searcher())

        @lru_cache(maxsize=1024)
        def lookup(field, value):
            schema, reader = readers[field]
            result = reader.search(tantivy.Query.term_query(schema, field, value), 2)
            if not result.count:
                return None
            if result.count != 1:
                return {'ambiguous': result.count}
            doc = reader.doc(result.hits[0][1]).to_dict()
            return {k: doc[k][0] for k in ('pmid', 'pid', 'pmcid', 'abstract', 'text') if doc.get(k)}

        yield lookup


def record(qid, kind, target, **fields):
    return dict(qid=qid, kind=kind, target=target, errors=[], notes=[], **fields)


def document(lookup, field, key, row):
    if field == 'pmid' and (not isinstance(key, str) or not re.fullmatch(r'[1-9][0-9]*', key)):
        row['errors'].append('invalid_pmid')
        return None
    doc = lookup(field, key)
    if doc is None:
        row['errors'].append('missing_' + field)
    elif 'ambiguous' in doc:
        row['errors'].append('ambiguous_' + field)
    elif doc.get(field) != key:
        row['errors'].append('wrong_' + field)
    else:
        return doc
    return None


def sentence_ranges(text):
    """Map the harness's verbatim sentence split back to half-open character offsets."""
    ranges, end = [], 0
    for sentence in sentences(text):
        start = text.index(sentence, end)
        end = start + len(sentence)
        ranges.append((start, end))
    return ranges


def check_quote(row, doc, quote, ids, require_ids):
    """Check raw text and ID reconstruction independently; don't hide a bad ID behind a text hit."""
    errors = row['errors']
    abstract = (doc or {}).get('abstract') or ''
    if doc and not abstract:
        errors.append('missing_abstract')
    if not isinstance(quote, str) or not quote.strip():
        errors.append('missing_quote')
        quote = ''
    ranges = sentence_ranges(abstract)
    if quote and abstract:
        row['quote_sha256'] = digest(quote)
        row['raw_exact'] = quote in abstract
    if ids is None and not require_ids:
        if quote and abstract:
            start = abstract.find(quote)
            if start >= 0:
                row.update(offsets=[[start, start + len(quote)]], reconstructed=quote)
                if abstract.find(quote, start + 1) >= 0:
                    row['notes'].append('multiple_raw_matches')
            else:
                errors.append('format_only' if norm(quote) in norm(abstract) else 'quote_mismatch')
        return
    if not isinstance(ids, list) or not ids:
        errors.append('missing_ids')
        return
    row['ids'] = ids
    numbers = []
    for ref in ids:
        m = ABSTRACT.fullmatch(str(ref))
        if not m:
            errors.append(f'invalid_id:{ref}')
        elif m[1] != row['pmid']:
            errors.append(f'wrong_pmid:{ref}')
        elif abstract and int(m[2]) >= len(ranges):
            errors.append(f'missing_sentence:{ref}')
        else:
            numbers.append(int(m[2]))
    if len(numbers) != len(ids) or not abstract:
        return
    if numbers != sorted(set(numbers)):
        errors.append('unordered_or_duplicate_ids')
    offsets = [ranges[i] for i in numbers]
    joined = ' '.join(abstract[a:b] for a, b in offsets)
    adjacent = numbers == list(range(numbers[0], numbers[-1] + 1))
    raw = abstract[offsets[0][0]:offsets[-1][1]] if adjacent else None
    row.update(offsets=offsets, adjacent=adjacent, joined_exact=joined == quote,
               raw_at_ids=raw == quote, reconstructed=raw if adjacent else joined)
    if not quote:
        return
    if raw == quote:
        if joined != quote:
            row['notes'].append('raw_separator_preserved')
    elif joined == quote:
        row['notes'].append('joined_whitespace' if adjacent else 'noncontiguous_join')
    else:
        errors.append('format_only' if norm(joined) == norm(quote) else 'id_text_mismatch')


def annotated(gold, lookup, *, require_ids):
    qid = gold['qid']
    sources = gold.get('sources', [gold])
    pmids = gold['pmids']
    declared = [s.get('source_pmid') for s in sources]
    for pmid in sorted(set(pmids) - set(declared)):
        row = record(qid, 'source', f'source:{pmid}', pmid=pmid)
        row['errors'].append('missing_source_metadata')
        document(lookup, 'pmid', pmid, row)
        yield row
    for src in sources:
        pmid = src.get('source_pmid')
        row = record(qid, 'source', f'source:{pmid}', pmid=pmid)
        if pmid not in pmids:
            row['errors'].append('undeclared_pmid')
        if declared.count(pmid) > 1 or pmids.count(pmid) > 1:
            row['errors'].append('duplicate_source')
        doc = document(lookup, 'pmid', pmid, row)
        if 'abstract_sha256' in src:
            row['expected_sha256'] = src.get('abstract_sha256')
            if not row['expected_sha256']:
                row['errors'].append('missing_hash')
            if doc and doc.get('abstract'):
                row['local_sha256'] = digest(doc['abstract'])
                if row['expected_sha256'] and row['local_sha256'] != row['expected_sha256']:
                    row['errors'].append('abstract_hash_mismatch')
            elif doc:
                row['errors'].append('missing_abstract')
        yield row
        fields = [('scope', 'source_scope', 'scope_ids')]
        if 'study_identifier_span' in src or 'study_identifier_ids' in src:
            fields.append(('identifier', 'study_identifier_span', 'study_identifier_ids'))
        for kind, text_key, ids_key in fields:
            row = record(qid, kind, f'{kind}:{pmid}', pmid=pmid)
            if not doc:
                row['errors'].append('unresolved_source')
            check_quote(row, doc, src.get(text_key), src.get(ids_key), require_ids or ids_key in src)
            yield row
    for nugget in gold['nuggets']:
        pmid = nugget.get('source_pmid')
        row = record(qid, 'nugget', nugget['id'], pmid=pmid)
        if pmid not in pmids or pmid not in declared:
            row['errors'].append('undeclared_nugget_pmid')
        doc = document(lookup, 'pmid', pmid, row)
        check_quote(row, doc, nugget.get('source_span'), nugget.get('source_span_ids'),
                    require_ids or 'source_span_ids' in nugget)
        yield row


def resolve(ref, lookup):
    part = dict(id=ref, errors=[])
    abstract, passage = ABSTRACT.fullmatch(ref), PASSAGE.fullmatch(ref)
    if abstract:
        pmid, number = abstract.groups()
        doc = document(lookup, 'pmid', pmid, part)
        text = (doc or {}).get('abstract')
        part['pmid'] = pmid
    elif passage:
        pmcid, p, number = passage.groups()
        doc = document(lookup, 'pid', f'{pmcid}:{p}', part)
        text = (doc or {}).get('text')
        if doc:
            if doc.get('pmcid') != pmcid:
                part['errors'].append('wrong_pmcid')
            part['pmid'] = doc.get('pmid')
            pub = document(lookup, 'pmid', part['pmid'], part)
            if pub and pub.get('pmcid') != pmcid:
                part['errors'].append('pmcid_crosswalk_mismatch')
    else:
        part['errors'].append('invalid_id')
        return part
    if doc and not text:
        part['errors'].append('missing_abstract' if abstract else 'missing_passage_text')
    if text:
        ranges = sentence_ranges(text)
        if int(number) >= len(ranges):
            part['errors'].append('missing_sentence')
        else:
            a, b = ranges[int(number)]
            part.update(offsets=[a, b], text=text[a:b])
    return part


def trace_rows(lines):
    # Only project the join key and the two provenance fields; no other TSV data in the audit.
    header = next(lines).rstrip('\r\n').split('\t')
    columns = [header.index(key) for key in ('id', 'basis', 'spans')]
    for line in lines:
        cells = line.rstrip('\r\n').split('\t', max(columns) + 1)
        yield tuple(cells[i] for i in columns)


def demo(golds, trace, lookup):
    targets = {}
    for gold in golds:
        qid = gold['qid']
        for pmid in gold['pmids']:
            row = record(qid, 'reference', f'reference:{pmid}', pmid=pmid)
            doc = document(lookup, 'pmid', pmid, row)
            if pmid in gold['out_of_corpus_pmids']:
                if row['errors'] == ['missing_pmid']:
                    row['errors'].clear()
                    row['notes'].append('declared_out_of_corpus')
                elif doc:
                    row['errors'].append('unexpected_in_corpus')
            yield row
        for nugget in gold['nuggets']:
            key = qid.removeprefix('PMT2_') + '.' + nugget['id'].removeprefix('n')
            targets[key] = (qid, nugget['id'], gold['pmids'])
    seen = set()
    for key, basis, refs in trace:
        qid, target, pmids = targets.get(key, (None, key, []))
        row = record(qid, 'trace', target, trace_id=key, basis=basis, spans=refs)
        if not qid or key in seen:
            row['errors'].append('unknown_trace_key' if not qid else 'duplicate_trace_key')
        seen.add(key)
        if basis in ('partial', 'unknown'):
            row['unscored'] = True
        elif basis != 'full':
            row['errors'].append('invalid_basis')
        elif qid:
            groups = []
            for alternative in refs.split('/'):
                parts = [resolve(ref, lookup) for ref in alternative.split()]
                ok = bool(parts) and not any(p['errors'] for p in parts)
                groups.append(dict(complete=ok, parts=parts))
            row['groups'] = groups
            if not any(g['complete'] for g in groups):
                row['errors'].append('no_complete_group')
            elif not all(g['complete'] for g in groups):
                row['notes'].append('incomplete_alternative')
            # Demo reference lists are not closed sets of evidence IDs.
            row['additional_pmids'] = sorted({p['pmid'] for g in groups for p in g['parts']
                                              if p.get('pmid') and p['pmid'] not in pmids})
        yield row
    for key in sorted(targets.keys() - seen):
        qid, target, _ = targets[key]
        row = record(qid, 'trace', target, trace_id=key)
        row['errors'].append('missing_trace')
        yield row


def report(rows):
    rows = list(rows)
    for row in rows:
        if row['errors']:
            row['status'] = 'failed'
        elif row.get('unscored'):
            row['status'] = 'unscored'
        elif 'declared_out_of_corpus' in row['notes']:
            row['status'] = 'expected_missing'
        elif 'noncontiguous_join' in row['notes'] or 'joined_whitespace' in row['notes']:
            row['status'] = 'joined_only'
        else:
            row['status'] = 'verified'
    groups = [g for r in rows for g in r.get('groups', [])]
    summary = dict(qids=len({r['qid'] for r in rows if r['qid']}),
                   kinds=Counter(r['kind'] for r in rows), statuses=Counter(r['status'] for r in rows),
                   notes=Counter(note for r in rows for note in r['notes']),
                   hashes=sum('local_sha256' in r for r in rows),
                   raw_misses=sum(r.get('raw_exact') is False for r in rows),
                   basis=Counter(r['basis'] for r in rows if 'basis' in r),
                   groups=len(groups), complete_groups=sum(g['complete'] for g in groups),
                   parts=sum(len(g['parts']) for g in groups))
    return dict(summary=summary, records=rows)


def write_exceptions(payload, stream):
    writer = csv.writer(stream, delimiter='\t', lineterminator='\n')
    writer.writerow(['category', 'source', 'qid', 'target', 'status', 'detail', 'ids'])
    for category, sources in payload.items():
        for name, batch in sources.items():
            for row in batch['records']:
                detail = row['errors'] + row['notes']
                if row.get('unscored'):
                    detail.append(row['basis'])
                if row.get('additional_pmids'):
                    detail.append('additional_pmids:' + ','.join(row['additional_pmids']))
                if detail:
                    writer.writerow([category, name, row['qid'], row['target'], row['status'],
                                     ';'.join(detail), row.get('spans') or ' '.join(map(str, row.get('ids', [])))])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--index', type=Path, required=True)
    parser.add_argument('--ef2-gold', type=Path, required=True)
    args = parser.parse_args()
    out = ROOT / 'data' / 'benchmark_sources'
    out.mkdir(parents=True, exist_ok=True)
    primary, diagnostics = {}, {}
    paths = sorted((ROOT / 'eval').glob('dev_*_gold.jsonl'))
    paths += [ROOT / 'eval' / 'w8_holdout_gold.jsonl']
    paths += [ROOT / 'eval' / f'w{i}_extension_gold.jsonl' for i in (9, 10, 11, 12, 14, 16, 17)]

    def golds(path):
        with path.open(encoding='utf-8') as stream:
            for line in stream:
                if line.strip():
                    yield json.loads(line)

    with open_sources(args.index, out) as lookup:
        def audit(path, require_ids=True):
            return report(row for q in golds(path) for row in annotated(q, lookup, require_ids=require_ids))

        for path in paths:
            primary[path.stem.removesuffix('_gold')] = audit(path, not path.name.startswith('dev_'))
        results = ROOT / 'docs/results'
        with (results / '2026-12-17-w6-trace.tsv').open(encoding='utf-8') as trace:
            primary['demo_w6'] = report(demo(golds(ROOT / 'eval/demo_gold_v2.jsonl'), trace_rows(trace), lookup))
        for name in ('w19', 'w19b'):
            diagnostics[name] = audit(results / name / 'gold.jsonl')
        diagnostics['ef2'] = audit(args.ef2_gold)
    payload = dict(primary=primary, diagnostic=diagnostics)
    path = out / 'audit.json'
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    with (out / 'exceptions.tsv').open('w', encoding='utf-8', newline='') as stream:
        write_exceptions(payload, stream)
    failed = False
    for category, sources in payload.items():
        for name, batch in sources.items():
            summary = batch['summary']
            print(category, name, json.dumps(summary, sort_keys=True))
            failed |= bool(summary['statuses']['failed'] or summary['groups'] != summary['complete_groups'])
    print(path, sha256(path.read_bytes()).hexdigest())
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
