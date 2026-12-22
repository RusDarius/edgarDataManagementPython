import json
import tempfile
import unittest
from pathlib import Path


class TestPackDigest(unittest.TestCase):
    def test_id_pattern_whole_tokens(self):
        from generic_utils.pack_digest import id_pattern

        r = id_pattern(["NASDAQ:MU", "OMXCOP:NOVO_B"])
        self.assertTrue(r.search("held NASDAQ:MU at 800"))
        self.assertFalse(r.search("NASDAQ:MUX is another name"))
        self.assertFalse(r.search("XNASDAQ:MU"))
        self.assertTrue(r.search("OMXCOP:NOVO_B, NASDAQ:NVDA"))
        self.assertIsNone(id_pattern([]))

    def test_digest_lines_head_ids_keep_and_cut(self):
        from generic_utils.pack_digest import digest_lines, id_pattern

        lines = ["summary line\n", "second\n", "row NASDAQ:AAPL\n", "row NASDAQ:MU one\n", "SECTION A:\n",
                 "row NASDAQ:MU two\n", "x" * 50 + "\n", "SECTION B:\n"]
        kept, cnt = digest_lines(lines, head=2, id_re=id_pattern(["NASDAQ:MU"]), id_lines=1,
                                 keep=["^SECTION"], keep_lines=1, width=20)
        self.assertEqual([k["n"] for k in kept], [1, 2, 4, 5])
        self.assertEqual([k["why"] for k in kept], ["head", "head", "id", "keep"])
        self.assertEqual(cnt["lines_total"], 8)
        self.assertEqual(cnt["id_kept"], 1)
        self.assertEqual(cnt["keep_kept"], 1)
        kept2, _ = digest_lines(lines, head=7, id_re=None, id_lines=0, width=20)
        self.assertTrue(kept2[-1]["text"].endswith("...[+30]"))

    def test_build_and_write_on_a_pack(self):
        from generic_utils.pack_digest import build_digest, digest_text, write_digest

        with tempfile.TemporaryDirectory() as tmp:
            pack = Path(tmp) / "briefing_pack_x"
            (pack / "alpha").mkdir(parents=True)
            (pack / "beta").mkdir()
            (pack / "digest").mkdir()
            (pack / "briefing_pack.json").write_text(json.dumps({"book": [{"symbol": "NASDAQ:MU"}, {"symbol": "XETR:VUAA"}]}),
                                                     encoding="utf-8")
            (pack / "alpha" / "highlights.log").write_text("a1\na2\na3 NASDAQ:MU\na4 NYSE:CI\na5\n", encoding="utf-8")
            (pack / "beta" / "highlights.log").write_text("b1\nb2\n", encoding="utf-8")
            (pack / "digest" / "highlights.log").write_text("own folder\n", encoding="utf-8")
            extra = Path(tmp) / "update.md"
            extra.write_text("# update\nflag 1\nflag 2\n", encoding="utf-8")
            recipe = {"width": 100, "default": {"head": 1, "id_lines": 5}, "suites": [{"name": "beta", "head": 5}],
                      "skip": ["digest"], "other_suites": True}
            payload = build_digest(pack, recipe, ids=["NYSE:CI"], extra_files=[f"{extra}::2"])
            names = [s["suite"] for s in payload["suites"]]
            self.assertEqual(names[1:], ["beta", "alpha"])
            self.assertTrue(names[0].endswith("update.md"))
            alpha = [x["text"] for x in payload["lines"] if x["suite"] == "alpha"]
            self.assertEqual(alpha, ["a1", "a3 NASDAQ:MU", "a4 NYSE:CI"])
            self.assertEqual(payload["spec"]["named_ids"], ["NYSE:CI"])
            text = digest_text(payload)
            self.assertIn("## alpha (3 of 5 lines", text)
            self.assertIn("... (1 lines)", text)
            self.assertIn("more lines: alpha/highlights.log", text)
            self.assertNotIn("own folder", text)
            out = write_digest(payload, pack / "digest")
            self.assertTrue(Path(out["digest"]).exists())
            self.assertTrue((pack / "digest" / "pack_digest.duckdb").exists())


if __name__ == "__main__":
    unittest.main()
