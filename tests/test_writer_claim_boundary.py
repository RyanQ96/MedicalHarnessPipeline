"""Offline regression witness, never loaded by the harness. Coverage of a witness is not entailment."""
from hashlib import sha256
import json
from pathlib import Path
import unittest


# Frozen P7 W16 09, single-publication paths before aliasing. Test the narrower
# evidence boundary, not a semantic verdict or a rule for any other question.
NEEDS = (frozenset(('S2', 'S4', 'S6')), frozenset(('S5', 'S7', 'S3')))


def available_origins(bindings, required):
    return [any(witness <= set(path) for path in bindings) for witness in required]


def original_failure(folder):
    manifest = (folder / 'results.lock').read_bytes()
    if sha256(manifest).hexdigest() != 'd794f35238b095dfe6206718b9daf8400035bd19257ca0fc2661d52db260be1e':
        raise ValueError('wrong experiment')
    raw = (folder/'outputs/2.json').read_bytes()
    if sha256(raw).hexdigest() != json.loads(manifest)['data/p7/outputs/2.json']:
        raise ValueError('wrong witness')
    output = json.loads(raw)
    record = output['result']['arms']['B']
    if not (record['final_indices'] == [1, 2] and record['lineage'][0]['uses'] == ['U1', 'U2']):
        raise ValueError('first break moved')
    paths = [r['source_ids'] for r in record['post']]
    return available_origins(paths, NEEDS)


class ClaimBoundaryTest(unittest.TestCase):
    def test_two_valid_ids_do_not_ground_both_sides(self):
        a, b, context = ['S2', 'S6', 'S4'], ['S7', 'S5'], ['S8', 'S3', 'S1', 'S5']
        self.assertEqual(available_origins([a+b, context], NEEDS), [True, False])
        self.assertEqual(available_origins([a, b+context], NEEDS), [True, True])
        self.assertEqual(available_origins([a+context, b], NEEDS), [True, False])

    def test_a_self_contained_contrast_need_not_split(self):
        witness = frozenset(('result-X', 'result-Y'))
        self.assertEqual(available_origins([['result-X', 'result-Y']], [witness]), [True])
        self.assertEqual(available_origins([['result-X'], ['result-Y']], [witness]), [False])


if __name__ == '__main__':
    import sys
    print('Original covered witnesses (not quality):', original_failure(Path(sys.argv[1])))
