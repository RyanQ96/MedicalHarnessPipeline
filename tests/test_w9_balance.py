"""Synthetic writer tests with no retrieval or model calls."""
from types import SimpleNamespace
from unittest import TestCase

from medharness import result_memory, study_graph
from medharness.pipeline import State


class BalancedWriterTests(TestCase):
    def test_round_robin_keeps_sparse_ids_and_whole_records(self):
        evidence, memory = ["title"], {}
        for key, count in (("a", 25), ("b", 1), ("c", 1)):
            for i in range(count):
                sid = f"{key}{i}"
                text = ("Survival" if i == 24 else "Frequency") + f" increased by {i}%."
                sp = dict(id=sid, key=key, view="abstract", text=text)
                memory[sid] = result_memory.validate([dict(line=1, quote=text, effect="increased")], [sp])
                evidence.append(sid)
        legacy = result_memory.paired_records(evidence, memory)
        self.assertEqual({r["paper"] for r, _ in legacy}, {"a"})
        rows = result_memory.paired_records(evidence, memory, balanced=True, question="Survival")
        self.assertEqual([r["line"] for r, _ in rows[:4]], ["E26", "E27", "E28", "E2"])
        self.assertLessEqual(len(rows), 20)
        self.assertLessEqual(max(map(len, result_memory._render_views(rows).values())), 6000)
        for source, _ in rows:
            self.assertEqual(source["quote"], memory[source["span"]][0]["quote"])

    def test_soft_floor_preserves_local_context_only(self):
        h = SimpleNamespace(cfg=dict(claim_verification=dict(workers=1, writer_memory=True),
                                     writer_input=dict(study=True), result_view=dict(mode="graph")))
        s = State("synthetic", "Survival")
        for sid, text in [
            ("a0", "We assigned participants at random."),
            ("a1", "An additional note."),
            ("b0", "Controls received usual care."),
            ("a2", "Survival increased by 10%."),
            ("a3", "Only in the prespecified subgroup."),
            ("b1", "Survival was unchanged."),
        ]:
            sp = dict(id=sid, key=sid[0], view="abstract", text=text)
            s.spans[sid] = sp
            s.evidence.append(sid)
            rows = [dict(line=1, quote=text, outcome="Survival")] if sid == "a2" else []
            s.events.append(dict(stage="result_memory", sources=[sid], results=result_memory.validate(rows, [sp])))
        before = list(s.evidence)
        self.assertEqual(study_graph.writer_input(h, s)[0], set(before))
        h.cfg["writer_input"]["balanced"] = True
        ids, _ = study_graph.writer_input(h, s)
        event = s.events[-1]
        self.assertEqual(event["qualifier_spans"], ["a0", "a3"])
        self.assertEqual(event["memory"]["findings"][0]["line"], "E4")
        self.assertEqual(set(event["pinned"]), {"a0", "a2", "a3"})
        self.assertTrue(set(event["pinned"]) <= ids)
        self.assertEqual(event["target_chars"], int(.55 * event["original_chars"]))
        self.assertGreater(event["overhead_chars"], 0)
        self.assertEqual(event["overhead_chars"], event["chars"] - event["target_chars"])
        self.assertEqual(s.evidence, before)
