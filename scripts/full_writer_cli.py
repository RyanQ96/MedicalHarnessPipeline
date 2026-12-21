"""Guard a single original, local CLI run. Invoked in the original checkout, never standalone."""
import json
import os
from pathlib import Path
import sys
from time import monotonic

import psutil

import medharness.cli as cli
from full_writer_meter import meter


def main(root):
    root = Path(root)
    lease = json.loads((root / "lease.json").read_text())
    if (Path(cli.__file__).resolve() != Path(lease["main"]) / "medharness/cli.py"
            or Path.cwd() != Path(lease["main"]) or os.getppid() != lease["supervisor"]
            or os.environ["CUDA_VISIBLE_DEVICES"] != lease["uuid"]):
        raise RuntimeError("Wrong source or supervised device")
    q = root.parent / "questions.jsonl"
    cfg = root.parent / "config.toml"
    ids = [qid for qid, _ in cli.load_questions(q)]

    def check():
        if (monotonic() >= lease["cutoff"] or os.getppid() != lease["supervisor"] or
                (root/"stop").exists() or monotonic() - float((root/"heartbeat").read_text()) > 12):
            raise RuntimeError("Supervisor inactive")
        for pid, port in lease["servers"]:
            if not any(x.status == "LISTEN" and x.laddr == ("127.0.0.1",port)
                       for x in psutil.Process(pid).net_connections(kind="tcp")):
                raise RuntimeError("Unowned service")

    check()
    import torch
    if torch.cuda.device_count() != 1:
        raise RuntimeError("Require one visible device")
    torch.cuda.set_per_process_memory_fraction(0.07, 0)
    with meter(root/"attempts", ids, check):
        sys.argv = ["medharness", "run", "--config", str(cfg), "--questions", str(q),
                    "--out", str(root/"run")]
        cli.main()


if __name__ == "__main__":
    main(sys.argv[1])
