import os
import tempfile
import unittest
from pathlib import Path

OLD = 1_700_000_000  # 2023-11-14, safely older than any min_age


class TempDirCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve() / "Downloads"
        self.root.mkdir()
        self._home = tempfile.TemporaryDirectory()
        self._old_home = os.environ.get("TIDYPLAN_HOME")
        os.environ["TIDYPLAN_HOME"] = self._home.name

    def tearDown(self) -> None:
        if self._old_home is None:
            os.environ.pop("TIDYPLAN_HOME", None)
        else:
            os.environ["TIDYPLAN_HOME"] = self._old_home
        self._tmp.cleanup()
        self._home.cleanup()

    def make(self, rel: str, text: str = "x", mtime: float = OLD) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        os.utime(path, (mtime, mtime))
        return path
