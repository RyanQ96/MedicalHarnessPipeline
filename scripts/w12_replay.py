"""Exploratory replay on the retired cohort using cached W11 inputs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from types import SimpleNamespace

from medharness import scope_synthesis, study_binding, report_reader
from medharness.cli import load_config
from medharness.llm import LLM
from scripts.w12_run import load_control, questions, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    base = args.root
    inputs = questions(base / "generation/questions.jsonl")
    path = base / "run/H"
    cfg = load_config("configs/w12_candidate.toml")
    verifier = LLM(**cfg["verifier"])
    for count, expected in [(32, True), (210, False)]:
        result, _, error = study_binding.ask(
            verifier, study_binding._VERIFY, dict(claim=f"The study enrolled {count} adults.",
            evidence=["Methods: This study enrolled 32 adults."]), report_reader._CHECK_SCHEMA, 1536)
        if error or result.get("supported") is not expected:
            raise RuntimeError(f"Verifier preflight failed: {error or result}")
    (path / "traces").mkdir(parents=True)
    h = SimpleNamespace(cfg=cfg, llm=LLM(**cfg["llm"]))

    def one(item):
        qid, question = item
        state = load_control(base / "run/A", qid, question)
        scope_synthesis.update(h, state, cfg["scope_synthesis"]["view"])
        if any("LLM request" in str(e.get("error")) for e in state.events):
            raise RuntimeError(f"Transport error in {qid}")
        row = save(path, state, cfg)
        print(qid, len(state.answer), flush=True)
        return row

    with ThreadPoolExecutor(5) as pool:
        answers = list(pool.map(one, inputs))
    (path / "answers.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in answers))
    (path / "manifest.json").write_text(json.dumps(dict(
        config=cfg, n=len(answers), errors=[], parent="cached A", development=True)))


if __name__ == "__main__":
    main()
