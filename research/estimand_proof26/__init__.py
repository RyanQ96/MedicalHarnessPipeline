"""Offline, direct-card provenance diagnostics."""


def prepare(state, summary):
    """Load native readers lazily so fictional tests can supply the index stub."""
    from .review import prepare as inventory
    return inventory(state, summary)
