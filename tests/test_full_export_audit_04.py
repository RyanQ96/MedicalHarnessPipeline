"""Fictional warehouse fixtures only. No corpus files, runner or generator."""

from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace
import unittest

from medharness import export
from scripts.full_export_audit_04 import audit

LEFT = "Inbound boxes were logged at the west gate."
RIGHT = "Damaged cartons moved to the east shelf."
EXTRA = 'The receipt lists "青" bins and a \\ label.'
OTHER = "The warehouse used a barcode scanner."


def stock(left=EXTRA, right=OTHER, field="record_id"):
    s = SimpleNamespace(
        qid="inventory", question="How were the boxes handled?", docs={}, spans={}, answer=[]
    )
    for key, first, extra in [("11", LEFT, left), ("22", RIGHT, right)]:
        s.docs[key] = dict(
            key=key,
            pmid=key,
            pmcid="PMC" + key,
            title="Store " + key,
            year=2025,
            abstract=first + "\n" + extra,
            passages={},
        )
        sid = key + "#a0"
        s.spans[sid] = dict(id=sid, key=key, view="abstract", section="Abstract", text=first)
    s.answer = [
        dict(text="The west gate recorded inbound boxes.", spans=["11#a0"]),
        dict(text="Two depots handled cartons.", spans=["22#a0", "11#a0"]),
    ]
    return s, export.render(s, "T", "S", field)


def add(base, *parts):
    row = deepcopy(base)
    for n, text in enumerate(parts):
        if text is not None:
            row["references"][n]["ref_excerpt"] += " ... " + text
    return row


def wire(row):
    return (json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8")


class J1Test(unittest.TestCase):
    def test_multiple_refs_per_answer_one_suffix_per_article(self):
        s, b = stock()
        c = add(b, EXTRA, OTHER)
        saved = deepcopy((s, b, c))
        r = audit(s, b, c)
        self.assertEqual((s, b, c), saved)
        self.assertEqual(r["changed"], 2)
        self.assertEqual(r["added_chars"], len(EXTRA) + len(OTHER) + 10)
        self.assertFalse(r["semantic_verified"])
        self.assertFalse(r["official_limits_verified"])
        for line, sid, pos, text in zip(
            r["references"], ["11#a1", "22#a1"], [[1, 2], [2]], [EXTRA, OTHER], strict=True
        ):
            self.assertEqual(line["sid"], sid)
            self.assertEqual(line["positions"], pos)
            self.assertEqual(s.docs[line["key"]]["abstract"][line["start"] : line["end"]], text)
            self.assertEqual(
                line["new_sha256"],
                sha256(c["references"][int(line["reference_id"]) - 1]["ref_excerpt"].encode()).hexdigest(),
            )
        self.assertEqual(r["byte_check"], "ordered_compact_utf8")
        raw = audit(vars(s), wire(b), wire(c))
        self.assertEqual(raw["byte_check"], "original_utf8")
        self.assertEqual(raw["row_sha256"], r["row_sha256"])
        self.assertEqual(raw["references"], r["references"])

    def test_citation_field_unchanged_and_no_op(self):
        for field in ("citation", "record_id"):
            s, b = stock(field=field)
            r = audit(s, b, deepcopy(b))
            self.assertEqual((r["changed"], r["added_chars"]), (0, 0))
            self.assertTrue(all(x["sid"] is None for x in r["references"]))
            self.assertEqual(audit(s, b, add(b, None, OTHER))["changed"], 1)
            c = add(b, EXTRA)
            c["references"][0]["citation" if field == "record_id" else "record_id"] = "PMID: 11"
            with self.assertRaises(ValueError):
                audit(s, b, c)
        s.answer = []
        empty = export.render(s, "T", "S")
        self.assertEqual(audit(s, empty, empty)["changed"], 0)
        with self.assertRaises(ValueError):
            audit(s, empty, b)

    def test_limit_is_per_ref_not_whole_row_utf8_bytes_or_total_excerpt(self):
        left = "箱" * 414 + "."
        right = "Box " + "y" * 410 + "!"
        s, b = stock(left, right)
        c = add(b, left, right)
        self.assertGreater(len(wire(c)) - len(wire(b)), 840)
        self.assertEqual(audit(s, wire(b), wire(c))["added_chars"], 840)
        self.assertGreater(len(c["references"][0]["ref_excerpt"]), 420)
        s, b = stock(left="X" + left)
        with self.assertRaisesRegex(ValueError, "limit"):
            audit(s, b, add(b, "X" + left))

    def test_already_cached_or_missing_abstract_address(self):
        s, b = stock()
        c = add(b, EXTRA)
        self.assertEqual(audit(s, b, c)["changed"], 1)
        sid = "11#a1"
        s.spans[sid] = dict(id=sid, key="11", view="abstract", section="Abstract", text=EXTRA)
        self.assertEqual(audit(s, b, c)["changed"], 1)
        for field, v in [
            ("key", "22"),
            ("view", "title"),
            ("id", "11#a2"),
            ("section", "X"),
            ("text", "other"),
        ]:
            t = deepcopy(s)
            t.spans[sid][field] = v
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit(t, b, c)

    def test_physical_fulltext_and_title(self):
        s, b = stock()
        doc = s.docs["11"]
        doc["passages"]["PMC11:3"] = dict(
            section="Dock", text="The boxes were dry. Another shelf was closed."
        )
        for sid, view, section, text in [
            ("11#t", "title", "Title", doc["title"]),
            ("PMC11:3.s1", "fulltext", "Dock", "Another shelf was closed."),
        ]:
            s.spans[sid] = dict(id=sid, key="11", view=view, section=section, text=text)
        s.answer[0]["spans"] = ["11#t", "PMC11:3.s1"]
        b = export.render(s, "T", "S")
        self.assertEqual(audit(s, b, add(b, EXTRA))["changed"], 1)
        with self.assertRaises(ValueError):
            audit(s, b, add(b, "The boxes were dry."))
        s.spans["PMC11:3.s1"]["text"] = "The boxes were dry."
        fake = export.render(s, "T", "S")
        with self.assertRaises(ValueError):
            audit(s, fake, fake)

    def test_wrong_document_ordinal_and_alias(self):
        s, b = stock()
        with self.assertRaises(ValueError):
            audit(s, b, add(b, OTHER))
        for field, v in [("pmid", "22"), ("key", "22"), ("pmcid", "PMC22"), ("pmid", "11, PMCID: PMC22")]:
            t = deepcopy(s)
            t.docs["11"][field] = v
            fake = export.render(t, "T", "S")
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit(t, fake, add(fake, EXTRA))
        s.spans["11#a0"]["text"] = EXTRA
        fake = export.render(s, "T", "S")
        with self.assertRaises(ValueError):
            audit(s, fake, add(fake, LEFT))

    def test_repeated_piece_overlap_and_ambiguous_origin(self):
        s, b = stock()
        with self.assertRaises(ValueError):
            audit(s, b, add(b, LEFT))
        with self.assertRaises(ValueError):
            audit(s, b, add(b, EXTRA + " ... " + EXTRA))
        for source, part in [
            (OTHER + " " + OTHER, OTHER),
            ("Box. New Box.", "Box."),
            (LEFT.upper(), LEFT.upper()),
            (LEFT.replace(" ", "  "), LEFT.replace(" ", "  ")),
        ]:
            s, b = stock(left=source)
            with self.subTest(source=source), self.assertRaises(ValueError):
                audit(s, b, add(b, part))

    def test_canonical_boundaries_no_truncation_or_hidden_join(self):
        cases = [
            ("Old boxes. New ones.", "Old boxes. New ones."),
            ("Old boxes. more boxes.", "Old boxes. more boxes."),
            ("Labels were green.", "green."),
            ("Label Dr. Brown arrived.", "Label Dr."),
            ("Blue boxes\nand more arrived.", "Blue boxes"),
            ("A ... B.", "A ... B."),
            ("Box…", "Box…"),
            ("Bad\u2028break.", "Bad\u2028break."),
            ("A\u200bB.", "A\u200bB."),
            ("Boxes shipped.", "Boxes shipped. "),
            ("A carton.", "a carton."),
            ("Box in Café.", "Box in Cafe\u0301."),
            ("Ring.", " ... Ring."),
        ]
        for source, part in cases:
            s, b = stock(left=source)
            with self.subTest(source=source), self.assertRaises(ValueError):
                audit(s, b, add(b, part))
        text = "Fig. 2 lists 2.5 crates at the second gate."
        s, b = stock(left=text)
        self.assertEqual(audit(s, b, add(b, text))["changed"], 1)

    def test_only_appending_not_inserting_deleting_or_merging(self):
        s, b = stock()
        for value in [
            EXTRA,
            EXTRA + " ... " + LEFT,
            LEFT + "..." + EXTRA,
            LEFT + " ...  " + EXTRA,
            LEFT + " ... ",
            LEFT + " ... " + EXTRA + " ... " + OTHER,
            LEFT.replace("west", "east") + " ... " + EXTRA,
        ]:
            c = deepcopy(b)
            c["references"][0]["ref_excerpt"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                audit(s, b, c)

    def test_field_injection_and_reorder(self):
        s, b = stock()

        def edits(c):
            a = c["sentences"][0]["sentence1"]
            ref = c["references"][0]
            return [
                lambda: c.update(extra="x"),
                lambda: c["metadata"].update(team_id="X"),
                lambda: c.update(response_str=c["response_str"] + " "),
                lambda: a.update(text="Different."),
                lambda: a.update(supported_citations=["2"]),
                lambda: a.update(supported_citations=[1]),
                lambda: a.update(supported_citations=("1",)),
                lambda: ref.update(reference_id="2"),
                lambda: ref.update(sidecar="J"),
                lambda: ref.update(record_id="PMID: 22"),
                lambda: c["references"].reverse(),
                lambda: c["sentences"].reverse(),
                lambda: c["references"].append(dict(ref)),
                lambda: c["references"].pop(),
                lambda: ref.update(reference_id=ref.pop("reference_id")),
                lambda: c.update(metadata=c.pop("metadata")),
            ]

        for i in range(len(edits(deepcopy(b)))):
            c = add(b, EXTRA)
            edits(c)[i]()
            with self.subTest(i=i), self.assertRaises(ValueError):
                audit(s, b, c)
        b["response_str"] = "Not the original."
        with self.assertRaises(ValueError):
            audit(s, b, add(b, EXTRA))

    def test_json_bytes_reject_duplicate_key_and_transport_drift(self):
        s, b = stock()
        raw = wire(b)
        new = wire(add(b, EXTRA, OTHER))
        for v in [
            new[:-1],
            new + b"\n",
            new.replace(b'"T"', b'"\\u0054"'),
            new.replace(b'": ', b'":', 1),
            new.replace(b'"reference_id": "1"', b'"reference_id": "1", "reference_id": "1"'),
            new.replace(b'"metadata"', b'"metadata": {},"metadata"', 1),
            b"\xff",
            b"[]",
            b"null",
        ]:
            with self.subTest(v=v[:12]), self.assertRaises(ValueError):
                audit(s, raw, v)
        with self.assertRaises(ValueError):
            audit(s, raw, b)
        with self.assertRaises(ValueError):
            audit(s, raw, raw.rstrip())
        self.assertEqual(audit(s, raw[:-1], new[:-1])["changed"], 2)

    def test_no_second_application_even_with_another_valid_new_sentence(self):
        s, b = stock(EXTRA + " " + OTHER)
        once = add(b, EXTRA)
        twice = add(once, OTHER)
        self.assertEqual(audit(s, b, once)["changed"], 1)
        with self.assertRaises(ValueError):
            audit(s, b, twice)
        with self.assertRaisesRegex(ValueError, "base_not_original_render"):
            audit(s, once, twice)

    def test_utf8_offsets_use_characters_not_encoded_bytes(self):
        # The non-ASCII prefix is not the addition, so a byte offset would be wrong.
        s, b = stock("庫房 📦.\n" + EXTRA)
        c = add(b, EXTRA)
        result = audit(s, json.dumps(b).encode(), json.dumps(c).encode())
        first = result["references"][0]
        self.assertEqual(first["sid"], "11#a2")
        self.assertEqual(first["start"], len(LEFT + "\n庫房 📦.\n"))
        self.assertEqual(first["end"] - first["start"], len(EXTRA))
        self.assertEqual(first["added_chars"], len(EXTRA) + 5)
        self.assertFalse(result["references"][1]["added_chars"])

    def test_every_raw_non_suffix_whitespace_insertion_fails(self):
        s, b = stock()
        c = add(b, EXTRA, OTHER)
        raw = wire(c)
        # Mutations in the answer, old excerpts, aliases, delimiters, metadata,
        # JSON punctuation or suffix spellings must not silently normalize away.
        for pos in range(len(raw) + 1):
            with self.subTest(pos=pos), self.assertRaises(ValueError):
                audit(s, wire(b), raw[:pos] + b" " + raw[pos:])

    def test_json_looking_text_cannot_add_fields(self):
        text = 'The label says "ref_excerpt": "extra" on the box.'
        s, b = stock(text)
        c = add(b, text)
        self.assertEqual(audit(s, wire(b), wire(c))["changed"], 1)
        c["references"][0]["extra"] = "added"
        with self.assertRaises(ValueError):
            audit(s, wire(b), wire(c))
