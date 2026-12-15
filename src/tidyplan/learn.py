"""Turn the corrections you make by hand into rules for next time.

After a run, if you drag a file from where tidyplan put it into another folder, that is the
best feedback there is. ``learn`` finds those files and drafts rules that send similar files
to the folder you chose. Nothing is written unless you ask for it.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from tidyplan.journal import runs
from tidyplan.rules import Rule, RuleSet, extension
from tidyplan.scan import STATE_DIR

STOPWORDS = {"the", "and", "for", "copy", "final", "file", "new", "img", "image", "document", "doc", "untitled",
             "version", "draft", "with", "from", "del", "los", "las", "para", "con", "una"}


@dataclass
class Correction:
    name: str
    planned: str  # folder tidyplan used
    actual: str  # folder you moved it to ("" = back to the top)
    rule: str | None


def _tokens(name: str) -> list[str]:
    stem = PurePosixPath(name).stem.lower()
    return [t for t in re.findall(r"[^\W\d_]+", stem) if len(t) >= 3 and t not in STOPWORDS]


def _index_files(root: Path) -> dict[tuple[str, int], list[str]]:
    found: dict[tuple[str, int], list[str]] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != STATE_DIR and not d.startswith(".")]
        for fn in filenames:
            full = Path(dirpath) / fn
            try:
                size = full.stat().st_size
            except OSError:
                continue
            found.setdefault((fn, size), []).append(full.relative_to(root).as_posix())
    return found


def corrections(root: Path) -> list[Correction]:
    root = root.resolve()
    files = None
    out: list[Correction] = []
    seen: set[str] = set()
    for run in reversed(runs(root)):
        if run.get("state") == "undone":
            continue
        for m in run["moves"]:
            if m["state"] != "done" or not m.get("dst") or m["dst"] in seen:
                continue
            seen.add(m["dst"])
            if (root / m["dst"]).is_file():
                continue
            if files is None:
                files = _index_files(root)
            name = PurePosixPath(m["dst"]).name
            matches = files.get((name, m["size"])) or files.get((PurePosixPath(m["src"]).name, m["size"]))
            if not matches:
                continue  # deleted or renamed: nothing to learn from
            actual = str(PurePosixPath(matches[0]).parent)
            planned = str(PurePosixPath(m["dst"]).parent)
            out.append(Correction(name, planned, "" if actual == "." else actual, m.get("rule")))
    return out


def propose(found: list[Correction]) -> list[Rule]:
    groups: dict[str, list[Correction]] = {}
    for c in found:
        if c.actual:
            groups.setdefault(c.actual, []).append(c)
    rules = []
    for folder, items in sorted(groups.items()):
        exts = sorted({extension(c.name) for c in items if extension(c.name)})
        token_sets = [set(_tokens(c.name)) for c in items]
        shared = set.intersection(*token_sets) if token_sets else set()
        if shared and len(items) == 1:
            words = [max(sorted(shared), key=len)]  # one example: keep only its most telling word
        elif shared:
            words = sorted(shared)
        else:
            words = sorted({max(ts, key=len) for ts in token_sets if ts})
        if not words:
            continue  # nothing but an extension: too broad to learn safely
        rules.append(Rule(name=f"Learned: {folder}", dest=folder, extensions=exts, name_contains=words,
                          learned=True))
    return rules


def merge(ruleset: RuleSet, learned: list[Rule]) -> RuleSet:
    """Put learned rules first (they are the most specific), merging any with the same name."""
    existing = {r.name.lower(): r for r in ruleset.rules}
    new_first: list[Rule] = []
    for rule in learned:
        old = existing.get(rule.name.lower())
        if old is not None:
            # an empty list means "any", so it stays empty when merged
            if old.extensions and rule.extensions:
                old.extensions = sorted(set(old.extensions) | set(rule.extensions))
            else:
                old.extensions = []
            old.name_contains = sorted(set(old.name_contains) | set(rule.name_contains))
        else:
            new_first.append(rule)
    return RuleSet(rules=new_first + ruleset.rules, settings=ruleset.settings)
