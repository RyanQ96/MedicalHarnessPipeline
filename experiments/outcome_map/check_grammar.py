"""Explicit CPU-only schema audit, separate from the runner. No service or weights."""
from importlib.metadata import distribution, version
import json
import os
import runpy

from medharness import _writer_contract as protocol, comparison_completion, full_writer
from medharness._writer_contract import require
from . import dev_a, dev_a_inputs as src, outcome_bridge as bridge


VALIDATOR = '8da5eed88d8dc2338681f216f39446e02ad833438dfe0139f9f3f9fa5c9212c6'


def compiler(role):
    from transformers import AutoTokenizer
    import xgrammar as xgr

    folder = src.MODELS / role
    manifest = src.parse(src.checked(src.MODELS / (role + '.manifest.json'), src.MANIFESTS[role][1]))
    for name in ('tokenizer.json', 'tokenizer_config.json', 'config.json', 'generation_config.json',
                 'vocab.json', 'merges.txt'):
        if name in manifest['files']:
            raw = src.checked(folder / name, manifest['files'][name]['sha256'])
            if name == 'config.json':
                config = src.parse(raw)
    tokenizer = AutoTokenizer.from_pretrained(str(folder), local_files_only=True, trust_remote_code=False)
    text = config.get('text_config', config)
    eos = text.get('eos_token_id', tokenizer.eos_token_id)
    info = xgr.TokenizerInfo.from_huggingface(tokenizer, vocab_size=text['vocab_size'],
                                               stop_token_ids=eos if isinstance(eos, list) else [eos])
    print(role, type(tokenizer).__name__, info.vocab_size, manifest['files']['tokenizer.json']['sha256'])
    return xgr.GrammarCompiler(tokenizer_info=info, max_threads=2, cache_enabled=False)


def audit():
    require(os.environ.get('CUDA_VISIBLE_DEVICES') == '' and os.environ.get('HF_HUB_OFFLINE') == '1',
            'CPU offline environment required')
    # Execute the installed standalone validator, without importing SGLang server initialization.
    package = distribution('sglang')
    path = package.locate_file('sglang/srt/constrained/json_schema_validation.py')
    src.checked(path, VALIDATOR)
    validator = runpy.run_path(str(path))
    validate = validator['validate_xgrammar_json_schema']
    print('sglang', package.version, VALIDATOR, 'xgrammar', version('xgrammar'))
    plan, items = dev_a._prepare()
    qwen = compiler('qwen')
    seen = set()

    def check(target, schema):
        validate(schema)
        key = json.dumps(schema, ensure_ascii=False, separators=(',', ':'))
        grammar = target.compile_json_schema(schema=key, any_whitespace=False, max_whitespace_cnt=None)
        require(grammar is not None, 'compilation failed')
        return key

    for item in items:  # Historical schema only; never regenerate the shared write.
        check(qwen, src.parse(item.shared[0])['response_format']['json_schema']['schema'])
    for job in plan['jobs']:
        item = items[job['index'] - 1]
        payload, _, _ = full_writer.project(item.state)
        request = bridge.prepare(payload, src.parse(item.shared[1])['value'], variant='map')
        original = request.schema
        fields = original['items']['properties']
        system = request.system
        if job['arm'] == 'direct':
            system = bridge.GEN
            del fields['map']
            original['items']['required'].remove('map')
        try:
            validate(original)
        except validator['UnsupportedJSONSchemaFeature'] as exc:
            require('uniqueItems' in str(exc), 'unexpected legacy incompatibility')
        else:
            raise ValueError('legacy schema unexpectedly accepted')
        # Independent reconstruction: verify the complete ordered wire, not just schema equality.
        del fields['sentences']['items']['properties']['uses']['uniqueItems']
        if job['arm'] == 'map':
            for side in ('left', 'right'):
                del fields['map']['items']['properties'][side]['uniqueItems']
        expected = protocol.wire('write', system, request.user, original, serialized=True)
        raw = dev_a.projection(item, job['arm'])
        require(raw == expected and src.digest(raw) == job['rewrite'], 'unexpected wire difference')
        seen.add(check(qwen, src.parse(raw)['response_format']['json_schema']['schema']))
    for size in range(1, 7):
        _, _, schema = comparison_completion.request('Q', {}, [dict(text='A.', source_ids=[])] * size,
                                                      explicit=True)
        check(qwen, schema)
    gpt = compiler('gpt')
    for schema in (protocol.LOCAL, protocol.GLOBAL):
        check(gpt, schema)
    print('legacy rejected / wire checked / rewrite compiled:', len(plan['jobs']), 'distinct:', len(seen),
          'frozen write schemas: 6 complete: 6 local: 1 whole: 1 plan:', src.digest(dev_a.encode(plan)))


if __name__ == '__main__':
    audit()
