"""Local P1 experiment only. No file access, transport, admission or answer selection."""
from copy import deepcopy
from hashlib import sha256
import json

from jsonschema import Draft202012Validator

from medharness import _writer_contract as protocol
from medharness._writer_contract import require
from . import outcome_bridge as bridge


def replay(payload, shared_write, summary):
    """Caller supplies the same original (.request bytes, .json bytes) to both arms."""
    request, receipt = shared_write
    schema = protocol.schema(payload, 'B')
    require(type(request) is bytes and type(receipt) is bytes
            and request == protocol.wire('write', protocol.WRITE, payload, schema),
            'shared write request drift')
    record = json.loads(receipt, object_pairs_hook=bridge._unique)
    require(set(record) == {'meta', 'value'}, 'unexpected receipt')
    meta, draft = record['meta'], record['value']
    p, c = meta['prompt'], meta['completion']
    require(meta['model'] == protocol.QWEN and meta['setting'] == 'qwen_off'
            and meta['http_status'] == 200 and meta['ok'] is True and meta['error'] is None
            and meta['finish'] == 'stop' and meta['truncated'] is False
            and meta['reasoning_chars'] == meta['reasoning_tokens'] == 0
            and type(p) is int and 0 < p <= 32768 - protocol.CAP['write']
            and type(c) is int and 0 < c <= protocol.CAP['write']
            and Draft202012Validator(schema).is_valid(draft), 'invalid shared write')
    summary['shared_write'] = dict(request_sha256=sha256(request).hexdigest(),
                                   receipt_sha256=sha256(receipt).hexdigest())
    return draft


def _wire_schema(schema):
    """SGLang rejects uniqueItems. Keep it authoritative at decode time in both arms."""
    wire = deepcopy(schema)
    fields = wire['items']['properties']
    arrays = [fields['sentences']['items']['properties']['uses']]
    if 'map' in fields:
        link = fields['map']['items']['properties']
        arrays.extend((link['left'], link['right']))
    for ids in arrays:
        require(ids['type'] == 'array' and ids['items']['type'] == 'string'
                and ids['items']['enum'] and ids['uniqueItems'] is True, 'unexpected ID schema')
        del ids['uniqueItems']
    return wire


def rewrite(payload, draft, variant, ask):
    """One active-only projection; direct omits only the map instructions and map field."""
    request = bridge.prepare(payload, draft, variant='map')
    schema = request.schema
    if variant == 'map':
        system, decode = request.system, request.decode_with_diagnostics
    else:
        require(variant == 'direct', 'unknown rewrite')
        system = bridge.GEN
        case = schema['items']
        del case['properties']['map']
        case['required'].remove('map')

        def decode(raw):
            data = bridge._load(raw)
            bridge._check(data, schema)
            sentences = data[0]['sentences']
            require(sum(len(s['text'].split()) for s in sentences) <= 210, 'word budget')
            return (*request._bind(sentences), [])

    return ask('rewrite', system, request.user, _wire_schema(schema), decode=decode)
