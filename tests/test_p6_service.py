"""Synthetic process and readiness checks only. No device or model access."""
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scripts import p6_service as svc


class Lifecycle(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        replace = patch.object(svc, "BASE", root / "service")
        replace.start()
        self.addCleanup(replace.stop)
        original = svc._runtime
        self.idle = Mock(return_value="fake")
        self.stop = Mock()
        self.calls = []

        def synthetic(folder):
            r = original(folder)
            r._check_idle = self.idle
            r._stop = self.stop
            r._drain = lambda pipe, ready, done, startup: ready.set()
            r.CACHE, r.STUBS = root / "fake", root / "a/b/c/stubs"
            r.STUBS.mkdir(parents=True, exist_ok=True)
            (r.STUBS / "libcuda.so").touch()
            for model in svc.PORTS:
                p = r.CACHE / ("models--" + model.replace("/", "--")) / "snapshots" / r.REVISIONS[model]
                p.mkdir(parents=True, exist_ok=True)
                (p / "config.json").touch()
                (p / "empty.safetensors").touch()

            def fake(cmd, **kwargs):
                self.calls.append((cmd, kwargs))
                return Mock(pid=7777, stdout=io.BytesIO(), returncode=0, poll=lambda: None)

            r.sp = SimpleNamespace(Popen=fake, DEVNULL=-3, PIPE=-1, STDOUT=-2)
            conns = [SimpleNamespace(laddr=(r.HOST, p), status="LISTEN") for p in svc.PORTS.values()]
            r.psutil = SimpleNamespace(Process=lambda pid: Mock(net_connections=lambda kind: conns))
            return r

        runtime = patch.object(svc, "_runtime", synthetic)
        runtime.start()
        self.addCleanup(runtime.stop)

    def test_order_cache_isolation_and_disposable_sockets(self):
        seen, caches = set(), {}
        for n, model in enumerate((svc.QWEN, svc.GPT) * 2 + (svc.QWEN,), 1):
            port = 32161 if n % 2 else 32162
            with svc.serving(model, n) as owner:
                self.assertEqual(owner, (7777, port))
                self.idle.assert_called_with(port)
                cmd, kwargs = self.calls[-1]
                self.assertTrue(kwargs["start_new_session"])
                self.assertEqual(cmd[cmd.index("--port")+1], str(port))
                self.assertIn(f"127.0.0.1:{port + 100}", cmd)
                env = kwargs["env"]
                alias = Path(env["TMPDIR"])
                self.assertNotIn(alias.resolve(), seen)
                seen.add(alias.resolve())
                self.assertFalse((alias / "old.socket").exists())
                (alias / "old.socket").touch()
                cache = env["TRITON_CACHE_DIR"]
                self.assertEqual(cache, caches.setdefault(model, cache))
                with self.assertRaises(BlockingIOError), svc.serving(model, n):
                    pass
            self.assertFalse(alias.is_symlink())
            with self.assertRaises(FileExistsError), svc.serving(model, n):
                pass
        self.assertEqual(len(set(caches.values())), 2)
        self.assertEqual(self.idle.call_count, 5)
        self.assertEqual(self.stop.call_count, 5)

    def test_no_retry_after_failure(self):
        with self.assertRaises(ValueError), svc.serving(svc.GPT, 1):
            pass
        with self.assertRaises(InterruptedError), svc.serving(svc.QWEN, 1):
            raise InterruptedError
        self.stop.assert_called_once()
        with self.assertRaises(FileExistsError), svc.serving(svc.QWEN, 1):
            pass
        with self.assertRaises(RuntimeError), svc.serving(svc.GPT, 4):
            pass
        self.assertEqual(len(self.calls), 1)

    def test_skip_empty_stages(self):
        with svc.serving(svc.GPT, 2):
            pass
        with svc.serving(svc.QWEN, 5):
            pass
        with self.assertRaises(RuntimeError), svc.serving(svc.GPT, 4):
            pass
        self.assertEqual(len(self.calls), 2)
