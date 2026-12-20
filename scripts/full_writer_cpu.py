"""CPU-only capacity check on artificial, unscored text in the original baseline."""
from hashlib import sha256
import json
import os
import resource
from time import monotonic


def main():
    assert os.environ.get("CUDA_VISIBLE_DEVICES") == ""
    assert os.environ.get("HF_HUB_OFFLINE") == os.environ.get("TRANSFORMERS_OFFLINE") == "1"
    from medharness.cli import load_config
    from medharness.pipeline import Harness
    import torch
    config = load_config("configs/w15_recheck.toml")
    digest = sha256(json.dumps(config, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert digest == "5de175be42e770007b9799cee10be552e49ca172f4893763a6d41a53d7979d79"
    config["dense"]["device"] = config["rerank"]["device"] = "cpu"
    t = monotonic()
    h = Harness(config)
    assert h.pmc and h.pubmed
    load_seconds = monotonic() - t
    query = "Fictional study of markers in trial subjects"
    t = monotonic()
    first = h.dense.search(query, 160)
    one = monotonic() - t
    t = monotonic()
    second = h.dense.search(query, 160)
    two = monotonic() - t
    assert len(set(first)) == len(first) == 160 and first == second
    texts = ["This synthetic text tests the encoder runtime without using trial evidence. " * 48] * 32
    t = monotonic()
    logits = h.encoder.score(query, texts)
    elapsed = monotonic() - t
    assert len(logits) == 32 and all(abs(x - logits[0]) < 1e-4 for x in logits)
    assert h.dense._matrix.device.type == h.encoder.model.device.type == "cpu"
    assert not torch.cuda.is_initialized()
    sizes = [h.pubmed.searcher.num_docs, h.pmc.searcher.num_docs] if hasattr(h.pubmed, "searcher") else None
    print(json.dumps(dict(base_config=digest, cpu_threads=torch.get_num_threads(), lexical_counts=sizes,
                 dense_ids=len(h.dense.pmids), load_s=load_seconds, first_s=one, warm_s=two,
                 rerank_32x512_s=elapsed, maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                 cuda_initialized=torch.cuda.is_initialized(), questions_read=0, llm_calls=0)))


if __name__ == "__main__":
    main()
