import json
import os
import unittest

from tests.helpers import TempDirCase
from tidyplan import journal, plan
from tidyplan.plan import Item, Plan
from tidyplan.rules import Rule, RuleSet
from tidyplan.scan import scan


class JournalTests(TempDirCase):
    def make_plan(self, rules=None):
        rules = rules or RuleSet(rules=[Rule(name="Docs", dest="Docs/{year}", extensions=["pdf"]),
                                        Rule(name="Images", dest="Images", extensions=["png"])])
        files, skipped = scan(self.root, rules_file="tidyplan.toml", min_age_seconds=0)
        return plan.build(self.root, files, skipped, rules, None)

    def test_apply_then_undo_restores_everything(self):
        a = self.make("a.pdf", "aaa")
        self.make("b.png", "bb")
        result = journal.apply(self.make_plan(), self.root)
        self.assertEqual(sorted(result.moved), [("a.pdf", "Docs/2023/a.pdf"), ("b.png", "Images/b.png")])
        self.assertFalse(a.exists())
        self.assertEqual((self.root / "Docs/2023/a.pdf").read_text(encoding="utf-8"), "aaa")
        undone = journal.undo(self.root)
        self.assertEqual(len(undone.moved), 2)
        self.assertEqual(a.read_text(encoding="utf-8"), "aaa")
        self.assertFalse((self.root / "Docs").exists())  # folders it made are gone again
        self.assertFalse((self.root / "Images").exists())
        with self.assertRaisesRegex(LookupError, "nothing to undo"):
            journal.undo(self.root)

    def test_never_overwrites(self):
        self.make("Images/b.png", "already here")
        self.make("b.png", "new")
        journal.apply(self.make_plan(), self.root)
        self.assertEqual((self.root / "Images/b.png").read_text(encoding="utf-8"), "already here")
        self.assertEqual((self.root / "Images/b (2).png").read_text(encoding="utf-8"), "new")
        journal.undo(self.root)
        self.assertEqual((self.root / "b.png").read_text(encoding="utf-8"), "new")
        self.assertTrue((self.root / "Images").exists())  # it was not ours to remove

    def test_changed_files_are_left_alone(self):
        path = self.make("a.pdf", "v1")
        p = self.make_plan()
        path.write_text("version two", encoding="utf-8")
        result = journal.apply(p, self.root)
        self.assertEqual(result.moved, [])
        self.assertEqual(result.skipped, [("a.pdf", "changed since the plan was made")])
        self.assertTrue(path.exists())

    def test_destination_outside_root_is_refused(self):
        path = self.make("a.pdf")
        st = path.stat()
        evil = Plan(str(self.root), "x", 0, [Item("a.pdf", "move", "../out", "model", None, 1, "", st.st_size,
                                                  st.st_mtime_ns)])
        result = journal.apply(evil, self.root)
        self.assertEqual(result.skipped[0][1], "destination is outside the folder")
        self.assertTrue(path.exists())

    def test_plan_for_another_folder_is_refused(self):
        other = self.root.parent / "Desktop"
        other.mkdir()
        with self.assertRaisesRegex(ValueError, "made for"):
            journal.apply(Plan(str(other), "x", 0, []), self.root)

    def test_a_file_where_a_folder_should_be(self):
        self.make("Images", "I am a file")
        self.make("b.png")
        result = journal.apply(self.make_plan(), self.root)
        self.assertIn("is a file", result.skipped[0][1])

    def test_undo_skips_files_you_moved_or_edited(self):
        self.make("a.pdf", "aaa")
        self.make("b.png", "bb")
        journal.apply(self.make_plan(), self.root)
        os.replace(self.root / "Images/b.png", self.root / "b-renamed.png")
        (self.root / "Docs/2023/a.pdf").write_text("edited a lot", encoding="utf-8")
        result = journal.undo(self.root)
        reasons = dict(result.skipped)
        self.assertIn("not there any more", reasons["Images/b.png"])
        self.assertIn("edited", reasons["Docs/2023/a.pdf"])
        self.assertTrue((self.root / "Docs/2023/a.pdf").exists())

    def test_undo_when_the_old_name_is_taken(self):
        self.make("a.pdf", "aaa")
        journal.apply(self.make_plan(), self.root)
        self.make("a.pdf", "a new download")
        result = journal.undo(self.root)
        self.assertEqual(result.moved, [("Docs/2023/a.pdf", "a (2).pdf")])
        self.assertEqual((self.root / "a.pdf").read_text(encoding="utf-8"), "a new download")

    def test_interrupted_run_can_be_undone(self):
        self.make("a.pdf", "aaa")
        self.make("b.png", "bb")
        journal.apply(self.make_plan(), self.root)
        run_file = next((self.root / ".tidyplan/runs").glob("*.json"))
        data = json.loads(run_file.read_text(encoding="utf-8"))
        # simulate a crash: b.png never moved (placeholder left), a.pdf moved but not marked done
        b = next(m for m in data["moves"] if m["src"] == "b.png")
        os.replace(self.root / b["dst"], self.root / "b.png")
        (self.root / b["dst"]).write_bytes(b"")
        for m in data["moves"]:
            m["state"] = "pending"
        data["state"] = "running"
        run_file.write_text(json.dumps(data), encoding="utf-8")
        result = journal.undo(self.root)
        self.assertEqual(result.moved, [("Docs/2023/a.pdf", "a.pdf")])
        self.assertTrue((self.root / "a.pdf").exists())
        self.assertTrue((self.root / "b.png").exists())
        self.assertFalse((self.root / "Images").exists())

    def test_runs_log_and_undo_by_id(self):
        self.make("a.pdf")
        first = journal.apply(self.make_plan(), self.root)
        self.make("c.png")
        journal.apply(self.make_plan(), self.root)
        self.assertEqual(len(journal.runs(self.root)), 2)
        journal.undo(self.root, first.run_id[:12])
        states = [r["state"] for r in journal.runs(self.root)]
        self.assertEqual(states, ["undone", "done"])
        with self.assertRaises(LookupError):
            journal.undo(self.root, "nope")

    def test_where_finds_files_from_anywhere(self):
        self.make("factura-nov.pdf")
        journal.apply(self.make_plan(), self.root)
        found = journal.where("FACTURA")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["dst"], "Docs/2023/factura-nov.pdf")
        self.assertTrue(found[0]["exists"])
        local = journal.where("factura", self.root)
        self.assertEqual(local[0]["src"], "factura-nov.pdf")
        journal.undo(self.root)
        self.assertFalse(journal.where("factura")[0]["exists"])
        self.assertEqual(journal.where("zzz"), [])

    def test_data_home_follows_platform(self):
        os.environ.pop("TIDYPLAN_HOME")
        self.assertEqual(journal.data_home().name, "tidyplan")
        os.environ["TIDYPLAN_HOME"] = self._home.name


if __name__ == "__main__":
    unittest.main()
