"""One archived regression witness. Never used to write, admit, route or score answers."""
from hashlib import sha256
import json
from pathlib import Path
import unittest


def facts(text):
    # Lexical diagnostic on the two historical English sentences only.
    return ('placebo' in text.lower(), '150 days' in text.lower())


def witness(root):
    frozen = (root/'results.lock').read_bytes()
    assert sha256(frozen).hexdigest() == 'f936eb4a163c442208ef8dabfd1e1931624efe00787d96f01c65a358dffeaf70'
    manifest = json.loads(frozen)
    def read(name, digest):
        raw = (root/name).read_bytes()
        assert sha256(raw).hexdigest() == digest
        return json.loads(raw)
    x = read('outputs/1.json',manifest['files']['outputs/1.json'])
    assert x['original']['metadata']['info_need_id'] == 'W16_EXT_07'
    assert all('placebo' in r['text'] for r in x['bindings'][:2])
    assert '150 days' in x['bindings'][4]['text'] and 'same period' in x['bindings'][4]['text']
    seen = {}
    for arm in ('B0','B1'):
        info = manifest['calls']['1.'+arm+'.write']
        wire = read('calls/1.'+arm+'.write.request',info['request'])
        payload = json.loads(wire['messages'][1]['content'])
        response = read('calls/1.'+arm+'.write.json',info['response'])['value']['sentences']
        version = x['candidates'][arm]
        assert version['outcome']['final_indices'] == [1,2,3,4] and not version['outcome']['fallback']
        assert [s['text'] for s in response] == [s['text'] for s in version['bindings']]
        assert not any(facts(s['text'])[0] for s in response)
        for j, key in enumerate(('32726528','35235726')):
            assert response[j]['uses'] == [payload['cards'][j]['id']]
            sources = [payload['sources'][k] for k in payload['cards'][j]['source_ids']]
            assert {z['record_id'] for z in sources} == {'PMID: '+key}
            assert all(facts(' '.join(z['text'] for z in sources)))
            assert [version['outcome']['aliases'][k] for k in payload['cards'][j]['source_ids']] == version['bindings'][j]['spans']
        seen[arm] = [facts(row['text']) for row in response[:2]]
        assert seen[arm] == [(False,True),(False,False)]
    return seen


class Regression(unittest.TestCase):
    def test_shared_time_does_not_replace_local_comparison(self):
        self.assertEqual(facts('Through 150 days in the first study.'),(False,True))
        self.assertEqual(facts('This was the second estimate.'),(False,False))
        self.assertEqual(facts('Through 150 days versus placebo.'),(True,True))


if __name__=='__main__':
    import sys
    print('Original and first repair (comparator, time) per raw sentence:',witness(Path(sys.argv[1])))
