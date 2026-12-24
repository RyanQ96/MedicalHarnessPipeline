"""Private import namespace for the opt-in batch runner only.

Resolve .llm locally, everything else (including .pipeline.Harness and its late
relative imports) from the unmodified checkout. No sys.modules replacement,
class mutation, thread-local binding or patching of the ordinary package.
"""
from pathlib import Path

__path__.append(str(Path(__file__).resolve().parents[3] / 'medharness'))
