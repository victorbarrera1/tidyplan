"""Rules: the reviewable middle step between a model's guess and a file move.

A rules file is plain TOML that a person can read, edit and keep in version control:

    [settings]
    min_age_seconds = 60
    confidence = 0.7

    [[rule]]
    name = "Invoices"
    dest = "Documents/Invoices/{year}"
    extensions = ["pdf"]
    name_contains = ["invoice", "factura", "receipt"]

Inside one rule every condition must hold; inside a list, any item may match.
Rules are tried top to bottom and the first match wins.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

RULES_FILE = "tidyplan.toml"
TEMPLATE_KEYS = ("year", "month", "day", "ext")
_SIZE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(b|kb|mb|gb)?\s*$", re.IGNORECASE)
_UNITS = {None: 1, "b": 1, "kb": 1024, "mb": 1024**2, "gb": 1024**3}


class RuleError(ValueError):
    """A rules file or a rule that cannot be used, with a message meant for people."""


@dataclass
class Settings:
    min_age_seconds: int = 60
    confidence: float = 0.7
    include_hidden: bool = False


@dataclass
class Rule:
    name: str
    dest: str
    extensions: list[str] = field(default_factory=list)
    name_contains: list[str] = field(default_factory=list)
    name_regex: str = ""
    min_size: int | None = None
    max_size: int | None = None
    older_than_days: float | None = None
    newer_than_days: float | None = None
    learned: bool = False

    def __post_init__(self) -> None:
        self.name = self.name.strip()
        if not self.name:
            raise RuleError("every rule needs a name")
        self.dest = check_dest(self.dest, self.name)
        self.extensions = sorted({e.lower().lstrip(".") for e in self.extensions if e.strip(".")})
        self.name_contains = [w.lower() for w in self.name_contains if w.strip()]
        if self.name_regex:
            try:
                self._regex = re.compile(self.name_regex, re.IGNORECASE)
            except re.error as exc:
                raise RuleError(f'rule "{self.name}": name_regex is not a valid pattern ({exc})') from exc
        else:
            self._regex = None
        if not (self.extensions or self.name_contains or self.name_regex):
            raise RuleError(
                f'rule "{self.name}" would match every file: give it extensions, name_contains or name_regex'
            )

    def matches(self, name: str, size: int, mtime: float, now: float) -> bool:
        lower = name.lower()
        ext = extension(name)
        if self.extensions and ext not in self.extensions:
            return False
        if self.name_contains and not any(word in lower for word in self.name_contains):
            return False
        if self._regex is not None and not self._regex.search(name):
            return False
        if self.min_size is not None and size < self.min_size:
            return False
        if self.max_size is not None and size > self.max_size:
            return False
        age_days = (now - mtime) / 86400
        if self.older_than_days is not None and age_days < self.older_than_days:
            return False
        if self.newer_than_days is not None and age_days > self.newer_than_days:
            return False
        return True

    def to_dict(self) -> dict:
        data: dict = {"name": self.name, "dest": self.dest}
        for key in ("extensions", "name_contains"):
            if getattr(self, key):
                data[key] = list(getattr(self, key))
        for key in ("name_regex", "min_size", "max_size", "older_than_days", "newer_than_days"):
            value = getattr(self, key)
            if value not in (None, ""):
                data[key] = value
        if self.learned:
            data["learned"] = True
        return data


@dataclass
class RuleSet:
    rules: list[Rule] = field(default_factory=list)
    settings: Settings = field(default_factory=Settings)

    def first_match(self, name: str, size: int, mtime: float, now: float) -> Rule | None:
        for rule in self.rules:
            if rule.matches(name, size, mtime, now):
                return rule
        return None

    def folders(self) -> list[str]:
        """Destination folders, without template parts, for a model to reuse."""
        seen: list[str] = []
        for rule in self.rules:
            base = "/".join(p for p in PurePosixPath(rule.dest).parts if "{" not in p)
            if base and base not in seen:
                seen.append(base)
        return seen


def extension(name: str) -> str:
    suffix = PurePosixPath(name).suffix.lower().lstrip(".")
    return suffix


def check_dest(dest: str, rule_name: str = "") -> str:
    """Keep every destination inside the folder being organized."""
    where = f'rule "{rule_name}": ' if rule_name else ""
    text = str(dest).strip().replace("\\", "/").strip("/")
    if not text:
        raise RuleError(f"{where}dest is empty")
    if re.match(r"^[A-Za-z]:", str(dest).strip()) or str(dest).strip().startswith(("/", "\\", "~")):
        raise RuleError(f"{where}dest must be a folder inside the organized folder, not an absolute path")
    parts = PurePosixPath(text).parts
    if not parts:
        raise RuleError(f"{where}dest is empty")
    if any(p in ("..", ".") for p in parts):
        raise RuleError(f"{where}dest cannot contain '.' or '..'")
    if any(p.startswith(".tidyplan") for p in parts):
        raise RuleError(f"{where}dest cannot point into tidyplan's own state folder")
    for key in re.findall(r"{([^}]*)}", text):
        if key not in TEMPLATE_KEYS:
            raise RuleError(f"{where}unknown placeholder {{{key}}} in dest (use {', '.join(TEMPLATE_KEYS)})")
    return "/".join(parts)


def render_dest(dest: str, name: str, mtime: float) -> str:
    when = datetime.fromtimestamp(mtime)
    return dest.format(
        year=f"{when.year:04d}",
        month=f"{when.month:02d}",
        day=f"{when.day:02d}",
        ext=extension(name) or "no-extension",
    )


def parse_size(value: object, rule_name: str, key: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise RuleError(f'rule "{rule_name}": {key} must be a size like 500 or "10MB"')
    if isinstance(value, int):
        return value
    match = _SIZE.match(str(value))
    if not match:
        raise RuleError(f'rule "{rule_name}": {key} must be a size like 500 or "10MB", got {value!r}')
    return int(float(match.group(1)) * _UNITS[(match.group(2) or "").lower() or None])


def _as_list(value: object, rule_name: str, key: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return list(value)
    raise RuleError(f'rule "{rule_name}": {key} must be a list of text values')


def _as_days(value: object, rule_name: str, key: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RuleError(f'rule "{rule_name}": {key} must be a number of days')
    return float(value)


KNOWN_RULE_KEYS = {
    "name", "dest", "extensions", "name_contains", "name_regex", "min_size", "max_size",
    "older_than_days", "newer_than_days", "learned",
}


def rule_from_dict(data: dict) -> Rule:
    if not isinstance(data, dict):
        raise RuleError("each [[rule]] must be a table")
    name = str(data.get("name", "")).strip() or "(unnamed)"
    unknown = sorted(set(data) - KNOWN_RULE_KEYS)
    if unknown:
        raise RuleError(f'rule "{name}": unknown key(s) {", ".join(unknown)}')
    if "dest" not in data:
        raise RuleError(f'rule "{name}" has no dest')
    return Rule(
        name=str(data.get("name", "")),
        dest=str(data["dest"]),
        extensions=_as_list(data.get("extensions"), name, "extensions"),
        name_contains=_as_list(data.get("name_contains"), name, "name_contains"),
        name_regex=str(data.get("name_regex", "") or ""),
        min_size=parse_size(data.get("min_size"), name, "min_size"),
        max_size=parse_size(data.get("max_size"), name, "max_size"),
        older_than_days=_as_days(data.get("older_than_days"), name, "older_than_days"),
        newer_than_days=_as_days(data.get("newer_than_days"), name, "newer_than_days"),
        learned=bool(data.get("learned", False)),
    )


def ruleset_from_dict(data: dict) -> RuleSet:
    raw = data.get("settings", {})
    if not isinstance(raw, dict):
        raise RuleError("[settings] must be a table")
    unknown = sorted(set(raw) - {"min_age_seconds", "confidence", "include_hidden"})
    if unknown:
        raise RuleError(f"[settings]: unknown key(s) {', '.join(unknown)}")
    settings = Settings()
    if "min_age_seconds" in raw:
        value = raw["min_age_seconds"]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise RuleError("[settings] min_age_seconds must be a whole number of seconds, 0 or more")
        settings.min_age_seconds = value
    if "confidence" in raw:
        value = raw["confidence"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
            raise RuleError("[settings] confidence must be a number between 0 and 1")
        settings.confidence = float(value)
    if "include_hidden" in raw:
        settings.include_hidden = bool(raw["include_hidden"])
    rules = [rule_from_dict(item) for item in data.get("rule", [])]
    names = [r.name.lower() for r in rules]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise RuleError(f"rule names must be unique, repeated: {', '.join(dupes)}")
    return RuleSet(rules=rules, settings=settings)


def load(path: Path) -> RuleSet:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise RuleError(f"no rules file at {path}. Run `tidyplan init` to draft one.") from exc
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise RuleError(f"{path} is not valid TOML: {exc}") from exc
    try:
        return ruleset_from_dict(data)
    except RuleError as exc:
        raise RuleError(f"{path}: {exc}") from exc


# --- writing -------------------------------------------------------------

def _toml_str(value: str) -> str:
    out = []
    for ch in value:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return _toml_str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    raise TypeError(f"cannot write {type(value).__name__} to TOML")


def dumps(ruleset: RuleSet, header: str = "") -> str:
    lines: list[str] = []
    if header:
        lines += [f"# {line}".rstrip() for line in header.splitlines()]
        lines.append("")
    s = ruleset.settings
    lines += [
        "[settings]",
        "# Files changed in the last N seconds are left alone (they may still be downloading).",
        f"min_age_seconds = {s.min_age_seconds}",
        "# A model's guess below this confidence leaves the file where it is.",
        f"confidence = {s.confidence!r}",
        f"include_hidden = {_toml_value(s.include_hidden)}",
    ]
    for rule in ruleset.rules:
        lines += ["", "[[rule]]"]
        lines += [f"{key} = {_toml_value(value)}" for key, value in rule.to_dict().items()]
    return "\n".join(lines) + "\n"


def save(ruleset: RuleSet, path: Path, header: str = "") -> None:
    text = dumps(ruleset, header)
    ruleset_from_dict(tomllib.loads(text))  # never write a file we could not read back
    path.write_text(text, encoding="utf-8", newline="\n")
