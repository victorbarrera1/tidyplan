"""Apply a plan with a journal, undo a whole run, and find where a file went.

Safety rules, enforced here and nowhere else:
- files are only moved, never deleted and never overwritten;
- every move stays inside the organized folder;
- a file that changed since the plan was made is left alone;
- each step is written to the journal before and after it happens, so an interrupted
  run can still be undone.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from tidyplan.plan import Plan, state_dir, write_atomic

RUNS = "runs"


@dataclass
class Result:
    run_id: str
    moved: list[tuple[str, str]] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)


def data_home() -> Path:
    override = os.environ.get("TIDYPLAN_HOME")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "tidyplan"


def inside(root: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def free_name(folder: Path, name: str) -> Path:
    """``name`` in ``folder``, or ``name (2)``, ``name (3)``... if it is taken."""
    candidate = folder / name
    stem, suffix = Path(name).stem, Path(name).suffix
    n = 2
    while candidate.exists() or candidate.is_symlink():
        candidate = folder / f"{stem} ({n}){suffix}"
        n += 1
    return candidate


def _reserve(folder: Path, name: str) -> Path:
    """Claim a free name atomically, so a file created meanwhile is never overwritten."""
    while True:
        target = free_name(folder, name)
        try:
            fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            continue
        os.close(fd)
        return target


def _move(src: Path, folder: Path, name: str) -> Path:
    target = _reserve(folder, name)
    _move_into(src, target)
    return target


def _move_into(src: Path, target: Path) -> None:
    """Move ``src`` onto ``target``, an empty placeholder this run just reserved."""
    try:
        os.replace(src, target)
    except OSError:
        try:
            shutil.copy2(src, target)  # another drive: copy, check, then remove the original
            if target.stat().st_size != src.stat().st_size:
                raise OSError("copy has a different size")
            src.unlink()
        except OSError:
            target.unlink(missing_ok=True)
            raise


def _rel(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


class Journal:
    def __init__(self, root: Path, run_id: str, header: dict) -> None:
        self.root = root
        self.path = state_dir(root) / RUNS / f"{run_id}.json"
        self.data = {**header, "run": run_id, "dirs": [], "moves": []}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(self.path, json.dumps(self.data, indent=2, ensure_ascii=False))


def apply(plan: Plan, root: Path, *, now: float | None = None) -> Result:
    root = root.resolve()
    if Path(plan.root).resolve() != root:
        raise ValueError(f"this plan was made for {plan.root}, not {root}")
    now = time.time() if now is None else now
    run_id = time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + "-" + uuid.uuid4().hex[:6]
    journal = Journal(root, run_id, {"root": str(root), "started": now, "model": plan.model, "state": "running"})
    journal.save()
    result = Result(run_id)
    for item in plan.moves:
        src = root / item.src
        if src.is_symlink() or not src.is_file():
            result.skipped.append((item.src, "no longer there"))
            continue
        st = src.stat()
        if st.st_size != item.size or st.st_mtime_ns != item.mtime_ns:
            result.skipped.append((item.src, "changed since the plan was made"))
            continue
        folder = root.joinpath(*PurePosixPath(item.dest or "").parts)
        if not inside(root, folder) or folder.resolve() == root:
            result.skipped.append((item.src, "destination is outside the folder"))
            continue
        missing = []
        probe = folder
        while not probe.exists():
            missing.append(probe)
            probe = probe.parent
        if not probe.is_dir():
            result.skipped.append((item.src, f"{_rel(root, probe)} is a file, not a folder"))
            continue
        for d in reversed(missing):
            d.mkdir()
            journal.data["dirs"].append(_rel(root, d))
        target = _reserve(folder, src.name)
        entry = {"src": item.src, "dst": _rel(root, target), "size": item.size, "mtime_ns": item.mtime_ns,
                 "by": item.by, "rule": item.rule, "confidence": item.confidence, "reason": item.reason,
                 "state": "pending"}
        journal.data["moves"].append(entry)
        journal.save()
        try:
            _move_into(src, target)
        except OSError as exc:
            target.unlink(missing_ok=True)
            entry["state"] = "failed"
            entry["error"] = str(exc)
            journal.save()
            result.skipped.append((item.src, f"could not move ({exc})"))
            continue
        entry["state"] = "done"
        journal.save()
        result.moved.append((item.src, entry["dst"]))
    journal.data["state"] = "done"
    journal.data["finished"] = time.time()
    journal.save()
    _index(root, run_id, journal.data["moves"])
    return result


def _index(root: Path, run_id: str, moves: list[dict]) -> None:
    """Remember every move in one place per user, so `tidyplan where` works from anywhere."""
    done = [m for m in moves if m["state"] == "done"]
    if not done:
        return
    home = data_home()
    try:
        home.mkdir(parents=True, exist_ok=True)
        with (home / "index.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
            for m in done:
                fh.write(json.dumps({"time": time.time(), "root": str(root), "run": run_id, "src": m["src"],
                                     "dst": m["dst"]}, ensure_ascii=False) + "\n")
    except OSError:
        pass  # the per-folder journal is the source of truth; the index is a convenience


def runs(root: Path) -> list[dict]:
    folder = state_dir(root) / RUNS
    if not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.glob("*.json")):
        try:
            out.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    return sorted(out, key=lambda r: r.get("started", 0))


def load_run(root: Path, run_id: str | None) -> dict:
    history = runs(root)
    if run_id:
        for r in history:
            if r["run"] == run_id or r["run"].startswith(run_id):
                return r
        raise LookupError(f"no run {run_id!r} in {root}")
    for r in reversed(history):
        if r.get("state") != "undone":
            return r
    raise LookupError(f"nothing to undo in {root}")


def undo(root: Path, run_id: str | None = None) -> Result:
    root = root.resolve()
    run = load_run(root, run_id)
    if run.get("state") == "undone":
        raise LookupError(f"run {run['run']} was already undone")
    journal = Journal(root, run["run"], {})
    journal.data = run
    result = Result(run["run"])
    for entry in reversed(run["moves"]):
        if entry["state"] not in ("done", "pending"):
            continue
        src = root / entry["src"]
        dst = root / entry["dst"]
        if entry["state"] == "pending":
            # interrupted mid-move: either the file never left, or it did and the journal missed it
            if src.exists():
                if dst.is_file() and dst.stat().st_size == 0:
                    dst.unlink()  # the empty placeholder reserved for the move
                entry["state"] = "not moved"
                continue
        if not dst.is_file() or dst.is_symlink():
            result.skipped.append((entry["dst"], "not there any more (moved or renamed since)"))
            entry["state"] = "missing at undo"
            continue
        if dst.stat().st_size != entry["size"]:
            result.skipped.append((entry["dst"], "edited since it was moved, left where it is"))
            entry["state"] = "changed at undo"
            continue
        src.parent.mkdir(parents=True, exist_ok=True)
        target = _move(dst, src.parent, src.name)
        entry["state"] = "undone"
        entry["restored_as"] = _rel(root, target)
        result.moved.append((entry["dst"], entry["restored_as"]))
        journal.save()
    for rel in reversed(run.get("dirs", [])):
        d = root / rel
        try:
            d.rmdir()  # only if empty: anything put there since stays
        except OSError:
            pass
    run["state"] = "undone"
    run["undone"] = time.time()
    journal.save()
    return result


def where(query: str, root: Path | None = None, limit: int = 20) -> list[dict]:
    """Find moves whose original or new name contains ``query`` (newest first)."""
    q = query.lower()
    found: list[dict] = []
    if root is not None:
        for run in runs(root):
            for m in run["moves"]:
                if m.get("dst") and (q in m["src"].lower() or q in m["dst"].lower()):
                    found.append({"time": run.get("started", 0), "root": run["root"], "run": run["run"],
                                  "src": m["src"], "dst": m["dst"], "state": m["state"]})
    else:
        index = data_home() / "index.jsonl"
        if index.exists():
            for line in index.read_text(encoding="utf-8").splitlines():
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if q in rec["src"].lower() or q in rec["dst"].lower():
                    found.append(rec)
    found.sort(key=lambda r: r.get("time", 0), reverse=True)
    for rec in found:
        here = Path(rec["root"]) / rec["dst"]
        rec["exists"] = here.is_file()
    return found[:limit]
