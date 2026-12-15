"""Find the files that are safe to consider for a move."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path

STATE_DIR = ".tidyplan"
PARTIAL_SUFFIXES = (".crdownload", ".part", ".partial", ".download", ".tmp", ".opdownload", ".!ut")
SYSTEM_NAMES = {"desktop.ini", "thumbs.db", ".ds_store", "icon\r"}
TEXT_SUFFIXES = {".txt", ".md", ".csv", ".json", ".log", ".py", ".js", ".ts", ".html", ".xml", ".yaml", ".yml",
                 ".toml", ".ini", ".sql", ".tex", ".rst"}


@dataclass(frozen=True)
class FileInfo:
    path: Path
    rel: str
    size: int
    mtime: float
    mtime_ns: int

    @property
    def name(self) -> str:
        return self.path.name


@dataclass
class Skipped:
    rel: str
    reason: str


def is_hidden(path: Path) -> bool:
    if path.name.startswith("."):
        return True
    attrs = getattr(os.stat(path, follow_symlinks=False), "st_file_attributes", 0)
    return bool(attrs & 0x2)  # FILE_ATTRIBUTE_HIDDEN on Windows


def scan(root: Path, *, rules_file: str, min_age_seconds: int = 60, include_hidden: bool = False,
         now: float | None = None) -> tuple[list[FileInfo], list[Skipped]]:
    """List the loose files directly inside ``root``.

    Only the top level is looked at: folders a person already made are their organization,
    not ours to undo. Links, partial downloads, system files and very fresh files are skipped.
    """
    now = time.time() if now is None else now
    files: list[FileInfo] = []
    skipped: list[Skipped] = []
    for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        name = entry.name
        if name == STATE_DIR or name == rules_file:
            continue
        if entry.is_symlink():
            skipped.append(Skipped(name, "link"))
            continue
        if not entry.is_file():
            continue
        if name.lower() in SYSTEM_NAMES:
            continue
        if not include_hidden and is_hidden(entry):
            skipped.append(Skipped(name, "hidden"))
            continue
        if name.lower().endswith(PARTIAL_SUFFIXES) or name.startswith("~$"):
            skipped.append(Skipped(name, "unfinished download or temporary file"))
            continue
        st = entry.stat()
        if now - st.st_mtime < min_age_seconds:
            skipped.append(Skipped(name, f"changed less than {min_age_seconds}s ago"))
            continue
        files.append(FileInfo(entry, name, st.st_size, st.st_mtime, st.st_mtime_ns))
    return files, skipped


def peek(path: Path, limit: int = 400) -> str:
    """First characters of a text file, for models that may read contents (opt-in)."""
    if path.suffix.lower() not in TEXT_SUFFIXES:
        return ""
    try:
        with path.open("rb") as fh:
            raw = fh.read(limit)
    except OSError:
        return ""
    return raw.decode("utf-8", errors="replace").replace("\x00", "")
