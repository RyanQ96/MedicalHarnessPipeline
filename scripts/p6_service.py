"""Up to five serial, single-attempt P6 lifetimes, using the pinned P5.M supervisor."""
from contextlib import contextmanager
import fcntl
from hashlib import sha256
from pathlib import Path
from types import ModuleType

from scripts.p5m_settings import GPT, QWEN

BASE = Path(__file__).resolve().parents[1] / "data/p6/service"
STAGES = (QWEN, GPT, QWEN, GPT, QWEN)
PORTS = {QWEN: 32161, GPT: 32162}
PIN = "81a8910d0f511c0160b09ed22cadc1afc4ee20c9e91ef9eec0f1a6339bfbb9a1"


def _runtime(folder):
    # Private namespace per lifetime. Never mutate an imported P5.M module.
    path = Path(__file__).with_name("p5m_serve.py")
    code = path.read_bytes()
    if sha256(code).hexdigest() != PIN:
        raise RuntimeError("Unexpected P5.M supervisor revision")
    runtime = ModuleType("_p6_supervisor")
    runtime.__file__ = str(path)
    exec(compile(code, str(path), "exec"), vars(runtime))
    runtime.BASE = folder
    runtime.PORTS = dict(PORTS)
    launch = runtime._launch_args

    def args(model, base, uuid):
        cmd, env = launch(model, base, uuid)
        cache = BASE / "jit" / ("qwen" if model == QWEN else "gpt")
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        # HOME, HF_HOME, TMPDIR and Unix sockets remain stage-specific.
        for key in ("TRITON_CACHE_DIR", "TORCHINDUCTOR_CACHE_DIR", "CUDA_CACHE_PATH", "SGLANG_CACHE_DIR"):
            env[key] = str(cache / Path(env[key]).name)
        return cmd, env

    runtime._launch_args = args
    return runtime


@contextmanager
def serving(model, stage):
    """Yield (pid, port) in order. The caller owns inference and probes."""
    if type(stage) is not int or not 1 <= stage <= len(STAGES) or STAGES[stage - 1] != model:
        raise ValueError("Wrong P6 stage or model")
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (BASE / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for i in range(1, len(STAGES) + 1):
            prior = BASE / str(i)
            if i > stage and prior.exists():
                raise RuntimeError("Cannot revisit a skipped P6 stage")
            if i < stage and prior.exists() and not (prior / "complete.json").is_file():
                raise RuntimeError("Previous P6 stage incomplete")
        folder = BASE / str(stage)
        folder.mkdir(mode=0o700)  # Reserve exactly once, even on interruption.
        runtime = _runtime(folder)
        with runtime.serving(model, 1) as owner:
            yield owner
        runtime._record(folder, "complete", model=model, stage=stage)
