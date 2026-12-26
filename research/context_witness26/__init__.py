"""Load the native reader only on demand, after any test-only index stub."""

from importlib import import_module

__all__ = ["propose", "request", "validate"]


def __getattr__(name):
    if name not in __all__:
        raise AttributeError(name)
    module = ".bridge" if name == "propose" else ".review"
    return getattr(import_module(module, __name__), name)
