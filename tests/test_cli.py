import contextlib
import io
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import TempDirCase
from tidyplan.cli import main


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


class CliTests(TempDirCase):
    def test_full_cycle(self):
        for name in ["factura-11.pdf", "Screenshot 2026.png", "setup.exe", "song.mp3", "thing.xyz"]:
            self.make(name)
        code, out, _ = run("init", self.root)
        self.assertEqual(code, 0, out)
        self.assertIn("Invoices and receipts", out)
        self.assertTrue((self.root / "tidyplan.toml").exists())

        code, out, _ = run("plan", self.root)
        self.assertEqual(code, 0)
        self.assertIn("4 to move", out)
        self.assertIn("Nothing has moved yet", out)
        self.assertTrue((self.root / "setup.exe").exists())

        code, out, _ = run("apply", self.root, "--yes")
        self.assertEqual(code, 0)
        self.assertIn("Moved 4 files", out)
        self.assertTrue((self.root / "Installers/setup.exe").exists())
        self.assertTrue((self.root / "thing.xyz").exists())

        code, out, _ = run("where", "setup")
        self.assertEqual(code, 0)
        self.assertIn(str(Path("Installers") / "setup.exe"), out)

        code, out, _ = run("log", self.root)
        self.assertIn("4 files", out)

        code, out, _ = run("undo", self.root)
        self.assertEqual(code, 0)
        self.assertIn("Put 4 files back", out)
        self.assertTrue((self.root / "setup.exe").exists())

    def test_learn_cycle(self):
        self.make("guia-calculo.pdf")
        run("init", self.root)
        run("plan", self.root)
        run("apply", self.root, "--yes")
        (self.root / "Uni").mkdir()
        (self.root / "Documents/PDF/guia-calculo.pdf").replace(self.root / "Uni/guia-calculo.pdf")
        code, out, _ = run("learn", self.root)
        self.assertIn("Learned: Uni", out)
        self.assertNotIn("Learned", (self.root / "tidyplan.toml").read_text(encoding="utf-8"))
        code, out, _ = run("learn", self.root, "--write")
        self.assertEqual(code, 0)
        self.assertIn('name = "Learned: Uni"', (self.root / "tidyplan.toml").read_text(encoding="utf-8"))
        run("undo", self.root)
        self.make("guia-calculo-2.pdf")
        code, out, _ = run("plan", self.root)
        self.assertIn("Uni/  (1)", out)

    def test_apply_asks_and_needs_a_terminal(self):
        self.make("a.pdf")
        run("init", self.root)
        run("plan", self.root)
        with mock.patch("sys.stdin", io.StringIO("")):
            code, _, err = run("apply", self.root)
        self.assertEqual(code, 1)
        self.assertIn("--yes", err)
        fake = mock.Mock()
        fake.isatty.return_value = True
        with mock.patch("sys.stdin", fake), mock.patch("builtins.input", return_value="n"):
            code, out, _ = run("apply", self.root)
        self.assertIn("Nothing moved", out)
        self.assertTrue((self.root / "a.pdf").exists())

    def test_helpful_errors(self):
        code, _, err = run("plan", self.root)
        self.assertEqual(code, 1)
        self.assertIn("tidyplan init", err)
        code, _, err = run("apply", self.root)
        self.assertIn("tidyplan plan", err)
        code, _, err = run("init", self.root)
        self.assertIn("no loose files", err)
        self.make("a.pdf")
        run("init", self.root)
        code, _, err = run("init", self.root)
        self.assertIn("--overwrite", err)
        (self.root / "tidyplan.toml").write_text('[[rule]]\nname = "x"\ndest = "../up"\nextensions = ["a"]\n',
                                                 encoding="utf-8")
        code, _, err = run("plan", self.root)
        self.assertIn("cannot contain", err)
        code, _, err = run("plan", self.root / "missing")
        self.assertIn("not a folder", err)
        code, _, err = run("plan", self.root, "--model", "gpt")
        self.assertEqual(code, 1)

    def test_refuses_home_folder(self):
        with mock.patch("pathlib.Path.home", return_value=self.root):
            code, _, err = run("plan", self.root)
        self.assertEqual(code, 1)
        self.assertIn("refusing", err)

    def test_json_output(self):
        self.make("a.pdf")
        run("init", self.root)
        code, out, _ = run("plan", self.root, "--json")
        self.assertIn('"action": "move"', out)


if __name__ == "__main__":
    unittest.main()
