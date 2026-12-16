"""Frozen MedCPT query/article reranker. The optional runtime loads local weights only."""
import math
from pathlib import Path
from threading import Lock


class CrossEncoder:
    """Return one raw relevance logit per text, in input order (higher is better)."""

    def __init__(self, cfg):
        self.batch_size = cfg.get("batch_size", 32)
        self.max_length = cfg.get("max_length", 512)
        self.device = cfg.get("device", "cuda:0")
        if type(self.batch_size) is not int or self.batch_size < 1:
            raise ValueError("batch_size must be a positive integer")
        if type(self.max_length) is not int or not 5 <= self.max_length <= 512:
            raise ValueError("MedCPT max_length must be between 5 and 512")
        path = Path(cfg["path"])
        if not path.is_dir():
            raise FileNotFoundError(f"Missing local cross-encoder directory: {path}")

        # Leave the basic BM25 harness usable without the optional dependencies.
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self._torch = torch
        self._lock = Lock()
        self.tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, trust_remote_code=False)
        model = AutoModelForSequenceClassification.from_pretrained(
            path, local_files_only=True, trust_remote_code=False, weights_only=True)
        if model.config.num_labels != 1:
            raise ValueError("Expected a cross-encoder with one logit per pair")
        self.model = model.to(self.device).eval()

    def score(self, question, texts):
        """Serialize callers sharing the tokenizer and bound GPU usage by batch_size."""
        scores = []
        with self._lock, self._torch.inference_mode():
            for start in range(0, len(texts), self.batch_size):
                batch = texts[start:start + self.batch_size]
                encoded = self.tokenizer([question] * len(batch), batch, padding=True, truncation=True,
                                         max_length=self.max_length, return_tensors="pt")
                logits = self.model(**encoded.to(self.device)).logits
                if tuple(logits.shape) != (len(batch), 1):
                    raise ValueError(f"Unexpected cross-encoder logits shape: {logits.shape}")
                scores.extend(logits[:, 0].tolist())
        if not all(math.isfinite(x) for x in scores):
            raise ValueError("Non-finite cross-encoder score")
        return scores
