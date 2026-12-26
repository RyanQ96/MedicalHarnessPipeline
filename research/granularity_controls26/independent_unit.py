"""Opt-in E24 shadow reader. Inputs are bytes of the pinned original; no file I/O."""
from hashlib import sha256

ORIGINAL = '61bf3728987c5110fd16d2233ad606b8e0dedcc572fb7eb1bc1b2f892b4859d4'
SHADOW = 'e0155940603a7ae1a17a8eb43bfa8a402ba71d67c83a12e770c03502215c80c1'
INDEPENDENCE = 'Choose the unit by asking whether the answer asserts independently verifiable results. A separate absolute observation for each group, time or outcome is its own proposition even when results are coordinated in one clause, share a subject, or use “respectively”. Expand only the governing conditions and pairing actually established in the answer into each such proposition, in order of mention. A relationship, effect estimate, interval or decision is a single proposition with all of its arguments and necessary qualifiers. Do not turn its components into independent observations. If the answer also separately asserts underlying observations, retain those as well. Do not infer a comparison merely from co-reported values.'


def reader(original: bytes, *, shadow: bool = False) -> bytes:
    """Build the exact reader tested on the fictional E24 controls, never a score override."""
    if type(shadow) is not bool or type(original) is not bytes:
        raise TypeError('expected protocol bytes and a boolean')
    marker = b'Item = [claims,events,skips].'
    if sha256(original).hexdigest() != ORIGINAL or original.count(marker) != 1:
        raise ValueError('unknown base reader')
    if not shadow:
        return original
    variant = original.replace(marker, INDEPENDENCE.encode() + b'\n' + marker)
    if sha256(variant).hexdigest() != SHADOW:
        raise ValueError('unregistered shadow rubric')
    return variant
