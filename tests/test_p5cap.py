import unittest
from types import SimpleNamespace
from scripts.p5cap_prepare import fits, metrics


class Cap(unittest.TestCase):
    def test_limit(self):
        for length, expected in [(30720, True), (30721, False)]:
            stub = SimpleNamespace(apply_chat_template=lambda *a, **kw: range(length))
            self.assertEqual(fits(stub, 'Test', {})['fits'], expected)

    def test_diagnostics_are_not_edits(self):
        items = ['Aa', 'Aa.', ' ', ',', 1] + ['B'] * 8
        before = list(items)
        values = metrics(items)
        self.assertEqual(values['excess'], 1)
        self.assertEqual(values['punctuation'], 1)
        self.assertEqual(values['blank'], 1)
        self.assertEqual(values['invalid'], 1)
        self.assertEqual(values['duplicates'], 8)
        self.assertEqual(items, before)
