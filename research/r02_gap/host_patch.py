"""Emit a standalone, uninstalled integration patch from the allowlisted host file only."""
import difflib
import hashlib
from pathlib import Path

SOURCE=Path('/home/qiurui96/MedicalHarnessReports/s02-selection-127b17f6/base/medharness/pipeline.py')


def transform(text):
    assert hashlib.sha256(text.encode()).hexdigest()=='a66afce2467ee07ae90c3bb3cfb1ed9c1fb47c2fd4d27c9ab24ff42a58570f4e'
    edits=[('    def acquire(self, s, leads=None):',
            '    def acquire(self, s, leads=None, *, r02=None):'),
           ('            s.log("expand", t0, usage, leads=leads)',
            '''            if r02 is not None:
                from .r02_gap.bridge import after_expand
                leads, exchange = after_expand(leads, r02, cfg)
                s.log("expand", t0, usage, leads=leads, r02=exchange)
            else:
                s.log("expand", t0, usage, leads=leads)'''),
           ('    def from_draft(self, s):',
            '''    def from_draft(self, s):
        r02 = None
        if (self.cfg.get("expansion") or {}).get("r02_gap") is True:
            from .r02_gap.bridge import before_verify
            r02 = before_verify(s, self.cfg)'''),
           ('        return s, bool(self.cfg.get("expansion") and self.acquire(s))',
            '''        if r02 is not None:
            return s, bool(self.acquire(s, r02=r02))
        return s, bool(self.cfg.get("expansion") and self.acquire(s))''')]
    for old,new in edits:
        assert text.count(old)==1
        text=text.replace(old,new)
    return text


if __name__=='__main__':
    orig=SOURCE.read_text()
    updated=transform(orig)
    compile(updated,'pipeline.py','exec')  # syntax only; no host module executed
    delta=''.join(difflib.unified_diff(orig.splitlines(True),updated.splitlines(True),
                  fromfile='a/medharness/pipeline.py',tofile='b/medharness/pipeline.py'))
    path=Path(__file__).with_name('host.patch')
    if path.exists():
        assert path.read_text()==delta
    else:
        with path.open('x') as f:
            f.write(delta)
    print('Unapplied patch',hashlib.sha256(delta.encode()).hexdigest())
