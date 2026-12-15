"""Build, save and show a plan. Building a plan never touches a file."""

from __future__ import annotations

import json
import os
import time
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

from tidyplan import __version__
from tidyplan.models import Model, Sample
from tidyplan.rules import RuleSet, render_dest
from tidyplan.scan import STATE_DIR, FileInfo, Skipped, peek

PLAN_FILE = "plan.json"


@dataclass
class Item:
    src: str
    action: str  # "move" or "keep"
    dest: str | None
    by: str  # "rule", "model" or "none"
    rule: str | None
    confidence: float
    reason: str
    size: int
    mtime_ns: int


@dataclass
class Plan:
    root: str
    model: str
    created: float
    items: list[Item] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    version: int = 1

    @property
    def moves(self) -> list[Item]:
        return [i for i in self.items if i.action == "move"]

    @property
    def kept(self) -> list[Item]:
        return [i for i in self.items if i.action == "keep"]

    def to_json(self) -> str:
        data = asdict(self)
        data["tidyplan"] = __version__
        return json.dumps(data, indent=2, ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str) -> Plan:
        data = json.loads(text)
        data.pop("tidyplan", None)
        items = [Item(**i) for i in data.pop("items", [])]
        return cls(items=items, **data)


def state_dir(root: Path) -> Path:
    return root / STATE_DIR


def build(root: Path, files: list[FileInfo], skipped: list[Skipped], ruleset: RuleSet, model: Model | None,
          *, share_text: bool = False, now: float | None = None) -> Plan:
    now = time.time() if now is None else now
    plan = Plan(root=str(root), model=model.name if model else "none", created=now)
    leftovers: list[FileInfo] = []
    for f in files:
        rule = ruleset.first_match(f.name, f.size, f.mtime, now)
        if rule is not None:
            plan.items.append(Item(f.rel, "move", render_dest(rule.dest, f.name, f.mtime), "rule", rule.name, 1.0,
                                   f'matched rule "{rule.name}"', f.size, f.mtime_ns))
        else:
            leftovers.append(f)
    if leftovers and model is not None:
        samples = [Sample(f.rel, f.size, (now - f.mtime) / 86400, peek(f.path) if share_text else "")
                   for f in leftovers]
        guesses = {g.rel: g for g in model.classify(samples, ruleset.folders())}
    else:
        guesses = {}
    threshold = ruleset.settings.confidence
    for f in leftovers:
        g = guesses.get(f.rel)
        if g is not None and g.dest and g.confidence >= threshold:
            plan.items.append(Item(f.rel, "move", g.dest, "model", None, round(g.confidence, 2),
                                   g.reason or "model guess", f.size, f.mtime_ns))
        elif g is not None and g.dest:
            plan.items.append(Item(f.rel, "keep", g.dest, "model", None, round(g.confidence, 2),
                                   f"not sure enough ({g.confidence:.2f} < {threshold:.2f}): {g.reason}".rstrip(": "),
                                   f.size, f.mtime_ns))
        else:
            why = g.reason if g is not None else "no rule matched"
            plan.items.append(Item(f.rel, "keep", None, "none", None, round(g.confidence, 2) if g else 0.0, why,
                                   f.size, f.mtime_ns))
    plan.skipped = [{"src": s.rel, "reason": s.reason} for s in skipped]
    return plan


def save(plan: Plan, root: Path) -> Path:
    folder = state_dir(root)
    folder.mkdir(exist_ok=True)
    path = folder / PLAN_FILE
    write_atomic(path, plan.to_json())
    return path


def load(root: Path) -> Plan:
    path = state_dir(root) / PLAN_FILE
    if not path.exists():
        raise FileNotFoundError(f"no saved plan in {root}. Run `tidyplan plan` first.")
    return Plan.from_json(path.read_text(encoding="utf-8"))


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def render(plan: Plan, *, show_skipped: bool = False) -> str:
    moves, kept = plan.moves, plan.kept
    folders: dict[str, list[Item]] = defaultdict(list)
    for item in moves:
        folders[item.dest or ""].append(item)
    lines = [f"Plan for {plan.root}: {len(moves)} to move into {len(folders)} folders, {len(kept)} to keep."]
    for dest in sorted(folders):
        group = folders[dest]
        lines.append("")
        lines.append(f"  {dest}/  ({len(group)})")
        for item in sorted(group, key=lambda i: i.src.lower()):
            why = f'rule "{item.rule}"' if item.by == "rule" else f"model {item.confidence:.2f}: {item.reason}"
            lines.append(f"    {item.src:<42} {why}")
    if kept:
        lines.append("")
        lines.append("  Stays where it is:")
        for item in sorted(kept, key=lambda i: i.src.lower()):
            lines.append(f"    {item.src:<42} {item.reason}")
    if show_skipped and plan.skipped:
        lines.append("")
        lines.append("  Not looked at:")
        for s in plan.skipped:
            lines.append(f"    {s['src']:<42} {s['reason']}")
    elif plan.skipped:
        lines.append("")
        lines.append(f"  {len(plan.skipped)} file(s) not looked at (use --verbose to list them).")
    return "\n".join(lines)
