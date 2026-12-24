"""Archive06 strict path adapter for the unmodified runner's pathlib write sites."""

from contextlib import contextmanager
import ctypes
import os
from pathlib import Path, PosixPath
import threading
from boundary import c


def dirsync(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish(src, dst):
    c.need(src.parent == dst.parent and src.name == dst.name + ".part", "rename_scope")
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    if rename(-100, os.fsencode(src), -100, os.fsencode(dst), 1) != 0:
        raise OSError(ctypes.get_errno(), "rename_noreplace")
    dirsync(src.parent)


class Store:
    def __init__(self, root, meter, trip, incident):
        self.root = root
        self.incident = incident
        self.meter = meter
        self.trip = trip
        self.lock = threading.RLock()

    def fail(self):
        self.trip("archive_failure")
        try:
            self.meter.fail("archive_failure")
        except Exception:
            pass

    @contextmanager
    def writer(self, name):
        stream = None
        path = self.root / name
        store = self
        written = [0]

        class File:
            def write(self, v):
                with store.lock:
                    try:
                        rule = store.meter.plan.rules[name.removesuffix(".part")]
                        c.need(len(v) <= rule.per_write, "write_budget")
                        raw = v.encode("utf-8") if isinstance(v, str) else v
                        store.meter.charge(name, len(raw))
                        c.need(stream.write(raw) == len(raw), "short_write")
                        written[0] += len(raw)
                        return len(v)
                    except BaseException:
                        store.fail()
                        raise

            def flush(self):
                with store.lock:
                    try:
                        stream.flush()
                    except BaseException:
                        store.fail()
                        raise

            def sync(self):
                with store.lock:
                    try:
                        self.flush()
                        os.fsync(stream.fileno())
                        c.need(os.fstat(stream.fileno()).st_size == written[0], "sync_length")
                    except BaseException:
                        store.fail()
                        raise

        try:
            with self.lock:
                self.meter.begin(name)
                root = (
                    self.incident
                    if self.meter.plan.rules[name.removesuffix(".part")].incident
                    else self.root
                )
                path = root / name
                c.need(
                    path.parent.resolve() == path.parent
                    and path.is_relative_to(root)
                    and ".." not in Path(name).parts,
                    "root",
                )
                stream = path.open("xb", buffering=0)
            file = File()
            yield file
            with self.lock:
                file.sync()
                size = os.fstat(stream.fileno()).st_size
                stream.close()
                dirsync(path.parent)
                self.meter.closed(name, size)
        except BaseException:
            with self.lock:
                self.fail()
                if stream is not None and not stream.closed:
                    stream.close()
            raise

    def seal(self, name, obj):
        raw = c.encode(obj) + b"\n"
        with self.writer(name) as f:
            f.write(raw)
        return c.sha(raw)

    def ready(self, name):
        with self.lock:
            try:
                self.meter.ready(name)
            except BaseException:
                self.fail()
                raise

    def paths(self):
        store = self

        class Managed(PosixPath):
            def rel(self):
                return str(self.relative_to(store.root))

            def open(self, mode="r", *args, **kwargs):
                if mode in ("x", "xb"):
                    return store.writer(self.rel())
                c.need(mode in ("r", "rb"), "unexpected_open")
                return super().open(mode, *args, **kwargs)

            def rename(self, target):
                with store.lock:
                    try:
                        store.meter.publish(
                            self.rel(),
                            target.rel(),
                            lambda src, dst: publish(store.root / src, store.root / dst),
                        )
                        return target
                    except BaseException:
                        store.fail()
                        raise

        return Managed
