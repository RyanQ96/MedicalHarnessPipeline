"""First compare inputs without keys, then check every field against a sealed, separate expectation."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from vector import compare

HERE = Path(__file__).resolve().parent


def read(name, sha):
    data = (HERE/name).read_bytes()
    if sha256(data).hexdigest() != sha:
        raise ValueError('Fixture drift: ' + name)
    return json.loads(data)


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',',':')).encode()).hexdigest()


def run():
    reg = read('registry.json','b1e8b56eba65a218ccf502c72306db0b06d56549fc8c00670262681cfab378a7')
    src = read('fixtures.json','fd148bbd44b6480d82a7dacba1d424333cb4e20145de2433ad1a42608c9d92f2')
    observed, hashes, stops = {}, {}, set()
    for name, patch in src['cases'].items():
        review = {**src['defaults'], **patch}
        for k in ('stop','after'):
            if review[k] is not None:
                review[k] = [src['tokens'][v] for v in review[k].split()]
        hashes[name] = fingerprint([reg,review])
        observed[name] = compare(reg, review)  # does not receive case name or expected vector
        assert hashes[name] == fingerprint([reg,review])
        if observed[name]['science'] is not None:
            stops.add(fingerprint(review['stop']))
    key = read('expectations.json','0e0acf36c9b297aa704376ce0396f1240f0ab754037423415968bae234d74498')
    assert observed.keys() == key['expect'].keys()
    misses = {}
    for name, row in observed.items():
        values = {**key['default'], **key['expect'][name]}
        expected = {k:values.pop(k) for k in ('status','action','cost')}
        expected['science'] = values if expected['status']=='verified' else None
        if row != expected:
            misses[name] = expected
    hidden = 'hidden_common_error'
    resolved = [r['science'] for r in observed.values() if r['science'] is not None]
    return dict(n=len(observed), statuses=dict(Counter(r['status'] for r in observed.values())),
                verified=len(resolved), unique_verified_stop_fixtures=len(stops),
                conditional_mismatches=sorted(set(misses)-{hidden}), expected_at_mismatch=misses,
                hidden_same_input=hashes['novel']==hashes[hidden],
                hidden_same_output=observed['novel']==observed[hidden],
                alias_same_output=observed['alias']==observed['novel'],
                unknown_cost=sum(r['cost'] is None for r in observed.values()),
                traces=observed)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args()
    results = run()
    text = json.dumps(results, indent=2)+'\n'
    target = HERE/'results.json'
    if args.check:
        if target.read_text()!=text:
            raise ValueError('Output changed')
    else:
        with target.open('x') as f:
            f.write(text)
    print(sha256(text.encode()).hexdigest(), json.dumps({k:v for k,v in results.items() if k!='traces'}))
