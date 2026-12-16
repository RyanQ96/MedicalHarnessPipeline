"""Cross-encoder contract tests without the optional model runtime."""
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, call, patch

from medharness.rerank import CrossEncoder


class CrossEncoderTests(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(path=Path(__file__).parent, device="cpu", batch_size=2, max_length=128)
        self.torch, self.transformers = MagicMock(), MagicMock()
        self.loader = self.transformers.AutoModelForSequenceClassification.from_pretrained
        self.loader.return_value.config.num_labels = 1
        self.tokenizer = self.transformers.AutoTokenizer.from_pretrained.return_value
        self.model = self.loader.return_value.to.return_value.eval.return_value

    def load(self):
        with patch.dict(sys.modules, torch=self.torch, transformers=self.transformers):
            return CrossEncoder(self.cfg)

    def test_local_frozen_weights_and_ordered_batches(self):
        encoder = self.load()
        self.loader.assert_called_once_with(self.cfg["path"], local_files_only=True, trust_remote_code=False,
                                            weights_only=True)
        self.transformers.AutoTokenizer.from_pretrained.assert_called_once_with(
            self.cfg["path"], local_files_only=True, trust_remote_code=False)
        self.loader.return_value.to.assert_called_once_with("cpu")
        outputs = []
        for logits in ([-2.0, 5.1], [0.2]):
            out = MagicMock()
            out.logits.shape = (len(logits), 1)
            out.logits.__getitem__.return_value.tolist.return_value = logits
            outputs.append(out)
        self.model.side_effect = outputs
        self.assertEqual(encoder.score("Q", ["A", "B", "C"]), [-2.0, 5.1, 0.2])
        opts = dict(padding=True, truncation=True, max_length=128, return_tensors="pt")
        self.assertEqual(self.tokenizer.call_args_list, [call(["Q", "Q"], ["A", "B"], **opts),
                                                        call(["Q"], ["C"], **opts)])
        self.torch.inference_mode.return_value.__enter__.assert_called_once()

    def test_empty_input_skips_forward(self):
        self.assertEqual(self.load().score("Q", []), [])
        self.tokenizer.assert_not_called()
        self.model.assert_not_called()

    def test_invalid_settings_or_scores(self):
        for cfg in [dict(batch_size=0), dict(max_length=513)]:
            with self.assertRaises(ValueError):
                CrossEncoder({**self.cfg, **cfg})
        self.loader.return_value.config.num_labels = 2
        with self.assertRaises(ValueError):
            self.load()
        self.loader.return_value.config.num_labels = 1
        encoder = self.load()
        self.model.return_value.logits.shape = (2, 1)
        with self.assertRaises(ValueError):
            encoder.score("Q", ["A"])
        self.model.return_value.logits.shape = (1, 1)
        self.model.return_value.logits.__getitem__.return_value.tolist.return_value = [float("nan")]
        with self.assertRaises(ValueError):
            encoder.score("Q", ["A"])
