import json
import tempfile
import unittest
from pathlib import Path


class TestJsonMerge(unittest.TestCase):
    def test_merge_patch_rfc7396(self):
        from generic_utils.json_merge import merge_patch

        target = {"a": {"b": 1, "c": [1, 2]}, "d": "x", "e": 5}
        patch = {"a": {"b": 2, "c": [3], "n": {"m": 1}}, "d": None, "f": True}
        out = merge_patch(target, patch)
        self.assertEqual(out, {"a": {"b": 2, "c": [3], "n": {"m": 1}}, "e": 5, "f": True})
        self.assertEqual(target["a"]["b"], 1)
        self.assertEqual(merge_patch({"a": 1}, [1, 2]), [1, 2])
        self.assertEqual(merge_patch([1], {"a": None, "b": 1}), {"b": 1})

    def test_changed_paths(self):
        from generic_utils.json_merge import changed_paths

        a = {"courses": {"NYSE:HEI.A": {"Course": "WAIT"}, "NASDAQ:MU": {"Course": "HOLD"}}, "x": [1]}
        b = {"courses": {"NYSE:HEI.A": {"Course": "NEW"}}, "x": [1], "y": 2}
        self.assertEqual(changed_paths(a, b), ["courses.NYSE:HEI.A.Course", "courses.NASDAQ:MU (deleted)", "y (added)"])

    def test_apply_patch_files_backup_and_dry_run(self):
        from generic_utils.json_merge import apply_patch_files

        with tempfile.TemporaryDirectory() as tmp:
            j = Path(tmp) / "judgment.json"
            j.write_text(json.dumps({"courses": {"NASDAQ:MU": {"Course": "HOLD", "Reason": "r"}}, "pages": {}}), encoding="utf-8")
            p = Path(tmp) / "patch.json"
            p.write_text(json.dumps({"courses": {"NASDAQ:MU": {"Course": "ADD"}}}), encoding="utf-8")
            dry = apply_patch_files(j, [str(p)], dry_run=True)
            self.assertEqual(dry["changed"], 1)
            self.assertEqual(json.loads(j.read_text(encoding="utf-8"))["courses"]["NASDAQ:MU"]["Course"], "HOLD")
            res = apply_patch_files(j, [str(p), '{"pages": {"brief": {"blocks": {"read": {"text": "t"}}}}}'])
            self.assertEqual(res["changed"], 2)
            new = json.loads(j.read_text(encoding="utf-8"))
            self.assertEqual(new["courses"]["NASDAQ:MU"], {"Course": "ADD", "Reason": "r"})
            self.assertEqual(new["pages"]["brief"]["blocks"]["read"]["text"], "t")
            self.assertTrue((Path(tmp) / "judgment.premerge.json").exists())


if __name__ == "__main__":
    unittest.main()
