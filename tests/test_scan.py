import os
import time
import unittest

from tests.helpers import TempDirCase
from tidyplan.scan import peek, scan


class ScanTests(TempDirCase):
    def names(self, **kw):
        files, skipped = scan(self.root, rules_file="tidyplan.toml", **kw)
        return [f.rel for f in files], {s.rel: s.reason for s in skipped}

    def test_top_level_files_only(self):
        self.make("a.pdf")
        self.make("Projects/b.pdf")
        self.make("tidyplan.toml")
        self.make(".tidyplan/plan.json")
        files, _ = self.names(min_age_seconds=0)
        self.assertEqual(files, ["a.pdf"])

    def test_skips_hidden_partial_and_system_files(self):
        for name in [".secret", "movie.mkv.crdownload", "big.part", "~$report.docx", "desktop.ini", "ok.txt"]:
            self.make(name)
        files, skipped = self.names(min_age_seconds=0)
        self.assertEqual(files, ["ok.txt"])
        self.assertEqual(skipped[".secret"], "hidden")
        self.assertIn("download", skipped["movie.mkv.crdownload"])
        self.assertNotIn("desktop.ini", skipped)

    def test_hidden_can_be_included(self):
        self.make(".bashrc")
        files, _ = self.names(min_age_seconds=0, include_hidden=True)
        self.assertEqual(files, [".bashrc"])

    def test_fresh_files_wait(self):
        self.make("old.zip")
        self.make("new.zip", mtime=time.time())
        files, skipped = self.names(min_age_seconds=60)
        self.assertEqual(files, ["old.zip"])
        self.assertIn("60s", skipped["new.zip"])

    @unittest.skipIf(os.name == "nt", "creating links needs extra rights on Windows")
    def test_links_are_never_followed(self):
        target = self.make("real.txt")
        os.symlink(target, self.root / "link.txt")
        files, skipped = self.names(min_age_seconds=0)
        self.assertEqual(files, ["real.txt"])
        self.assertEqual(skipped["link.txt"], "link")

    def test_peek_reads_text_only(self):
        txt = self.make("notes.md", "hola año\n" * 100)
        bin_ = self.make("photo.jpg", "binary")
        self.assertTrue(peek(txt).startswith("hola año"))
        self.assertLessEqual(len(peek(txt)), 400)
        self.assertEqual(peek(bin_), "")


if __name__ == "__main__":
    unittest.main()
