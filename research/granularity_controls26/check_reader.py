"""Offline: python3 -IBS research/granularity_controls26/check_reader.py /path/to/pinned/ir1_room.py"""
import ast
from pathlib import Path
import runpy
import sys


def check(source):
    mod = runpy.run_path(str(Path(__file__).with_name('independent_unit.py')))
    reader = mod['reader']
    assert reader(source) == source
    alt = reader(source, shadow=True)
    for other, flag, error in ((alt, True, ValueError), (source+b' ', False, ValueError),
                               (source, 1, TypeError), ('', True, TypeError)):
        try:
            reader(other, shadow=flag)
        except error:
            continue
        raise AssertionError('accepted non-protocol input')
    old, new = ast.parse(source), ast.parse(alt)
    def split(tree):
        node, = [n for n in tree.body if isinstance(n, ast.Assign) and
                 getattr(n.targets[0], 'id', None) == 'PROMPTS']
        prompts = ast.literal_eval(node.value)
        tree.body.remove(node)
        return prompts, ast.dump(tree)
    p, a = split(old)
    q, b = split(new)
    assert a == b and p.keys() == q.keys() == {'U','M','E'}
    assert p['M'] == q['M'] and p['E'] == q['E']
    addition = mod['INDEPENDENCE'] + '\n'
    assert q['U'].count(addition) == 1 and q['U'].replace(addition, '') == p['U']
    print('U-only shadow verified:', mod['SHADOW'])


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('do not disable assertions')
    check(Path(sys.argv[1]).read_bytes())
