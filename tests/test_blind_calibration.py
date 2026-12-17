"""Offline checks for the reviewer-facing packet, export schema and interactions."""
import json
import re
import shutil
import subprocess
import unittest

from scripts import blind_calibration as form


class BlindReviewTests(unittest.TestCase):
    def setUp(self):
        self.match = dict(id="a" * 20, task="match", claim="A > B", nugget="B < A",
                          question="Which?", excerpts=["Hidden"], decision=True, model="Hidden")
        self.support = dict(id="b" * 20, task="support", claim="OR 0.75",
                            question="Hidden", nugget="Hidden", v2=True, stratum="Hidden",
                            excerpts=["</script><script>alert(1)</script>", "α = 0.05"])
        self.data = form.batch([self.match, self.support])

    def test_masking_and_provenance(self):
        with self.assertRaises(ValueError):
            form.render(dict(self.data, private_key="Hidden"))
        page = form.render(self.data)
        self.assertNotIn("Hidden", page)
        self.assertNotIn("<script>alert(1)", page)
        self.assertNotIn("innerHTML", page)
        self.assertNotIn("fetch(", page)
        data = json.loads(page.split('id="packet">')[1].split("</script>")[0])
        self.assertEqual(data, self.data)
        for row in data["items"]:
            allowed = {"question", "nugget"} if row["task"] == "match" else {"excerpts"}
            self.assertEqual(set(row), {"task", "id", "claim"} | allowed)
        self.assertEqual(data, form.batch([self.support, dict(self.match, decision=False)]))
        updated = form.batch([self.match, dict(self.support, claim="corrected")])
        self.assertNotEqual(updated["batch_sha256"], data["batch_sha256"])

    def test_reject_invalid_inputs(self):
        for rows in [[], [self.match] * 2, [dict(self.match, task="other")],
                     [dict(self.match, id="groupA_positive")], [dict(self.match, question=" ")],
                     [dict(self.support, excerpts="")],
                     [dict(self.support, excerpts=[])], [dict(self.support, claim=None)],
                     [dict(self.match, id=f"{i:020x}") for i in range(51)]]:
            with self.assertRaises(ValueError):
                form.batch(rows)

    def test_unanswered_unsure_and_invalid_reviews(self):
        a, b = [dict(id=r["id"], task=r["task"], reviewed=True, decision=None,
                     reason="", batch_sha256=self.data["batch_sha256"]) for r in self.data["items"]]
        self.assertEqual(form.check(self.data, [dict(a, reviewed=False), b]),
                         dict(unanswered=1, yes=0, no=0, unsure=1))
        self.assertEqual(form.check(self.data, [dict(b, decision=False), dict(a, decision=True)]),
                         dict(unanswered=0, yes=1, no=1, unsure=0))
        for rows in [[a], [a, a], [a, dict(b, batch_sha256="wrong")], [a, dict(b, decision=0)],
                     [a, dict(b, reviewed=False, decision=False)], [a, dict(b, task="other")],
                     [a, dict(b, extra=1)], [a, dict(b, reason="📝" * 501)]]:
            with self.assertRaises(ValueError):
                form.check(self.data, rows)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime unavailable")
    def test_navigation_and_roundtrip(self):
        page = form.render(self.data)
        ids = re.findall(r' id="([^"]+)"', page)
        stub = r"""
const assert = require('node:assert/strict');
const Blob = require("buffer").Blob;
const window = {scrollTo(){}, addEventListener(){}};
const Option = function(text, value){this.value = value;};
const elements = new Map(IDS.map(id => [id, {
  options:[], add(x){this.options.push(x);}, setAttribute(k,v){this[k]=v;},
  append(){}, replaceChildren(){},
}]));
const document = {getElementById: id => elements.get(id), createElement: () => ({click(){}})};
elements.get("packet").textContent = JSON.stringify(DATA);
let exported;
URL.createObjectURL = f => {exported = f; return "blob:dummy";};
const setTimeout = () => {};
""".replace("IDS", json.dumps(ids)).replace("DATA", json.dumps(self.data))
        script = page.split("<script>")[1].split("</script>")[0]
        actions = r"""
(async () => {
  assert.equal(byId("meter").value, 0);
  byId("yes").onclick();
  byId("reason").oninput({target:{value:"Consider study A.\nβ"}});
  byId("next").onclick();
  byId("unsure").onclick();
  assert.equal(byId("meter").value, 2);
  byId("prev").onclick();
  assert.equal(byId("reason").value, "Consider study A.\nβ");
  byId("clear").onclick();
  assert.equal(byId("meter").value, 1);
  byId("next").onclick();
  byId("open").onclick();
  assert.equal(index, 0);
  byId("no").onclick();
  byId("save").onclick();
  const file = await exported.text();
  assert.deepEqual(restore(file), answers);
  for (const invalid of [
    [answers[0]], [answers[0],answers[0]],
    ...[{task:"unknown"},{id:"stale"},{decision:1},{reviewed:false},
         {batch_sha256:"stale"},{reason:[]},{reason:"a".repeat(1001)},{foo:true}]
        .map(change => [{...answers[0],...change}, answers[1]])
  ]) assert.throws(() => restore(invalid.map(r => JSON.stringify(r)).join("\n")));
  const load = text => byId("restore").onchange({target:{files:[new Blob([text])]}});
  await load("{");
  assert.equal(byId("status").className,"error");
  assert.equal(answers[0].decision,false);
  answers[0].decision = true;
  await load(file);
  assert.equal(answers[0].decision,false);
  process.stdout.write(file);
})().catch(e => {console.error(e); process.exitCode = 1;});
"""
        run = subprocess.run(["node"], input=stub + script + actions, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(form.check(self.data, list(map(json.loads, run.stdout.splitlines()))),
                         dict(yes=0, no=1, unsure=1, unanswered=0))


if __name__ == "__main__":
    unittest.main()
