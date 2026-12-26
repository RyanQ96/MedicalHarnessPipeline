"""One offline comparison at the checked-card to Writer boundary."""


def prepare(state, summary):
    """Build a detached request for one pair, or abstain."""
    from .review import prepare as build
    return build(state, summary)


def validate(state, summary, sent, reply):
    """Bind a parsed reply to the exact current pair. Never apply an edit."""
    from .review import validate as check
    return check(state, summary, sent, reply)
