"""Command line: init, plan, apply, undo, where, learn, log."""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

from tidyplan import __version__, journal, learn, plan, rules
from tidyplan.models import ModelError, Sample, get_model
from tidyplan.scan import peek, scan

HEADER = """Rules for tidyplan, drafted by {model} on {date}.
Read them, change anything you like, delete what you don't want. Rules are tried from the top
and the first match wins. Nothing moves until you run `tidyplan plan` and then `tidyplan apply`.
dest is a folder inside this one. Placeholders: {{year}} {{month}} {{day}} {{ext}}."""


def _out(text: str = "") -> None:
    print(text)


def _err(text: str) -> None:
    print(f"tidyplan: {text}", file=sys.stderr)


class CliError(Exception):
    """A problem to report in one line, without a traceback."""


def _root(arg: str, force: bool) -> Path:
    root = Path(arg).expanduser().resolve()
    if not root.is_dir():
        raise CliError(f"{root} is not a folder")
    if not force and (root == Path.home().resolve() or root == Path(root.anchor)):
        raise CliError(f"refusing to organize {root} itself; pick a folder like Downloads or Desktop "
                       "(or pass --force if you really mean it)")
    return root


def _fail(msg: str) -> int:
    _err(msg)
    return 1


def _rules_path(root: Path, arg: str | None) -> Path:
    return Path(arg).expanduser().resolve() if arg else root / rules.RULES_FILE


def cmd_init(args: argparse.Namespace) -> int:
    root = _root(args.folder, args.force)
    path = _rules_path(root, args.rules)
    if path.exists() and not args.overwrite:
        return _fail(f"{path} already exists. Edit it, or pass --overwrite to draft it again.")
    model = get_model(args.model)
    files, _ = scan(root, rules_file=path.name, min_age_seconds=0)
    if not files:
        return _fail(f"no loose files in {root} to learn from")
    now = time.time()
    samples = [Sample(f.rel, f.size, (now - f.mtime) / 86400, peek(f.path) if args.share_text else "")
               for f in files]
    drafted = model.propose_rules(samples)
    ruleset = rules.RuleSet(rules=drafted)
    rules.save(ruleset, path, HEADER.format(model=model.name, date=datetime.now().strftime("%Y-%m-%d")))
    _out(f"Drafted {len(drafted)} rules from {len(files)} files with {model.name}:")
    for rule in drafted:
        what = ", ".join(filter(None, [
            ("." + " .".join(rule.extensions)) if rule.extensions else "",
            ("names with " + " / ".join(rule.name_contains)) if rule.name_contains else "",
        ]))
        _out(f"  {rule.name:<24} -> {rule.dest:<30} {what}")
    _out("")
    _out(f"Review {path}, then run: tidyplan plan {args.folder}")
    return 0


def _load_rules(root: Path, args: argparse.Namespace) -> rules.RuleSet:
    return rules.load(_rules_path(root, args.rules))


def cmd_plan(args: argparse.Namespace) -> int:
    root = _root(args.folder, args.force)
    ruleset = _load_rules(root, args)
    if args.min_age is not None:
        ruleset.settings.min_age_seconds = args.min_age
    model = None if args.no_model else get_model(args.model)
    files, skipped = scan(root, rules_file=_rules_path(root, args.rules).name,
                          min_age_seconds=ruleset.settings.min_age_seconds,
                          include_hidden=ruleset.settings.include_hidden)
    built = plan.build(root, files, skipped, ruleset, model, share_text=args.share_text)
    saved = plan.save(built, root)
    if args.json:
        _out(built.to_json())
        return 0
    _out(plan.render(built, show_skipped=args.verbose))
    _out("")
    if built.moves:
        _out(f"Nothing has moved yet. The plan is saved in {saved.relative_to(root).as_posix()}.")
        _out(f"To do it: tidyplan apply {args.folder}")
    else:
        _out("Nothing to move.")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    root = _root(args.folder, args.force)
    try:
        saved = plan.load(root)
    except FileNotFoundError as exc:
        return _fail(str(exc))
    age = time.time() - saved.created
    if age > 24 * 3600 and not args.yes:
        return _fail("the saved plan is more than a day old. Run `tidyplan plan` again, or pass --yes.")
    moves = saved.moves
    if not moves:
        _out("The plan has nothing to move.")
        return 0
    folders = len({m.dest for m in moves})
    _out(f"About to move {len(moves)} files into {folders} folders inside {root}.")
    _out("Files are only moved, never deleted or overwritten. `tidyplan undo` puts them all back.")
    if not args.yes:
        if not sys.stdin.isatty():
            return _fail("not a terminal, so I can't ask. Pass --yes to apply the plan.")
        answer = input("Go ahead? [y/N] ").strip().lower()
        if answer not in ("y", "yes"):
            _out("Nothing moved.")
            return 0
    result = journal.apply(saved, root)
    (plan.state_dir(root) / plan.PLAN_FILE).unlink(missing_ok=True)
    _out(f"Moved {len(result.moved)} files (run {result.run_id}).")
    for src, why in result.skipped:
        _out(f"  skipped {src}: {why}")
    _out(f"Changed your mind? tidyplan undo {args.folder}")
    return 0


def cmd_undo(args: argparse.Namespace) -> int:
    root = _root(args.folder, args.force)
    try:
        result = journal.undo(root, args.run)
    except LookupError as exc:
        return _fail(str(exc))
    _out(f"Put {len(result.moved)} files back (run {result.run_id}).")
    for dst, why in result.skipped:
        _out(f"  left {dst}: {why}")
    return 0


def cmd_log(args: argparse.Namespace) -> int:
    root = _root(args.folder, args.force)
    history = journal.runs(root)
    if not history:
        _out("No runs yet.")
        return 0
    for run in history:
        when = datetime.fromtimestamp(run.get("started", 0)).strftime("%Y-%m-%d %H:%M")
        done = sum(1 for m in run["moves"] if m["state"] in ("done", "undone"))
        _out(f"{run['run']}  {when}  {done:>4} files  {run.get('state', '?'):<7} {run.get('model', '')}")
    return 0


def cmd_where(args: argparse.Namespace) -> int:
    root = _root(args.dir, True) if args.dir else None
    found = journal.where(args.query, root)
    if not found:
        _out(f"No moved file matches {args.query!r}.")
        return 1
    for rec in found:
        when = datetime.fromtimestamp(rec.get("time", 0)).strftime("%Y-%m-%d")
        status = "" if rec["exists"] else "  (not there any more: moved, renamed or undone since)"
        _out(f"{rec['src']}  ->  {Path(rec['root']) / rec['dst']}  [{when}]{status}")
    return 0


def cmd_learn(args: argparse.Namespace) -> int:
    root = _root(args.folder, args.force)
    found = learn.corrections(root)
    if not found:
        _out("No corrections found: every file is still where tidyplan put it.")
        return 0
    _out(f"You moved {len(found)} file(s) after tidyplan sorted them:")
    for c in found:
        _out(f"  {c.name}: {c.planned}/ -> {c.actual or '(top folder)'}/")
    proposed = learn.propose(found)
    if not proposed:
        _out("Not enough in the names to write a safe rule from these.")
        return 0
    _out("")
    _out("Suggested rules (they go first, so they win over broader ones):")
    for r in proposed:
        _out(f"  {r.name:<30} -> {r.dest:<24} .{' .'.join(r.extensions)} names with {' / '.join(r.name_contains)}")
    path = _rules_path(root, args.rules)
    if args.write:
        merged = learn.merge(rules.load(path), proposed)
        header = "Rules for tidyplan. Learned rules come first."
        rules.save(merged, path, header)
        _out(f"Added to {path}.")
    else:
        _out(f"Add them with: tidyplan learn {args.folder} --write")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tidyplan",
        description="Let a model draft folder rules, review the plan, apply it, and undo it in one command.",
    )
    p.add_argument("--version", action="version", version=f"tidyplan {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp: argparse.ArgumentParser, folder: bool = True) -> None:
        if folder:
            sp.add_argument("folder", nargs="?", default=".", help="folder to organize (default: current)")
        sp.add_argument("--rules", help="rules file (default: <folder>/tidyplan.toml)")
        sp.add_argument("--force", action="store_true", help="allow your home folder or a drive root")

    def modelopts(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--model", help="builtin (default), ollama:<model> or openai:<model>; or set TIDYPLAN_MODEL")
        sp.add_argument("--share-text", action="store_true",
                        help="let the model read the first lines of text files (off: it only sees names and sizes)")

    sp = sub.add_parser("init", help="draft a rules file from the files in a folder")
    common(sp)
    modelopts(sp)
    sp.add_argument("--overwrite", action="store_true", help="replace an existing rules file")
    sp.set_defaults(func=cmd_init)

    sp = sub.add_parser("plan", help="show what would move, and why (moves nothing)")
    common(sp)
    modelopts(sp)
    sp.add_argument("--no-model", action="store_true", help="use only the rules; leave everything else in place")
    sp.add_argument("--min-age", type=int, help="seconds a file must be untouched (overrides the rules file)")
    sp.add_argument("--json", action="store_true", help="print the plan as JSON")
    sp.add_argument("-v", "--verbose", action="store_true", help="also list the files that were not looked at")
    sp.set_defaults(func=cmd_plan)

    sp = sub.add_parser("apply", help="carry out the saved plan, with a journal")
    common(sp)
    sp.add_argument("-y", "--yes", action="store_true", help="don't ask for confirmation")
    sp.set_defaults(func=cmd_apply)

    sp = sub.add_parser("undo", help="put every file of a run back where it was")
    common(sp)
    sp.add_argument("--run", help="run id from `tidyplan log` (default: the latest)")
    sp.set_defaults(func=cmd_undo)

    sp = sub.add_parser("log", help="list past runs")
    common(sp)
    sp.set_defaults(func=cmd_log)

    sp = sub.add_parser("where", help="find where a file went")
    sp.add_argument("query", help="part of the file name")
    sp.add_argument("--dir", help="search only this folder's history")
    sp.set_defaults(func=cmd_where)

    sp = sub.add_parser("learn", help="turn files you moved by hand into rules")
    common(sp)
    sp.add_argument("--write", action="store_true", help="add the suggested rules to the rules file")
    sp.set_defaults(func=cmd_learn)
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (CliError, rules.RuleError, ModelError, ValueError) as exc:
        return _fail(str(exc))
    except KeyboardInterrupt:
        _err("stopped")
        return 130
