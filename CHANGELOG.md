# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-15

### Added

- `tidyplan init` drafts a `tidyplan.toml` rules file from the file names in a folder.
- `tidyplan plan` shows every planned move with its rule or the model's confidence and reason, and moves nothing.
- `tidyplan apply` moves files with a journal: never deletes, never overwrites, stays inside the folder and skips
  files that changed since the plan.
- `tidyplan undo` reverts a whole run, including runs that were interrupted.
- `tidyplan where` finds where a moved file went, from any folder.
- `tidyplan learn` turns files you moved by hand after a run into new rules.
- `tidyplan log` lists past runs.
- Models: `builtin` offline heuristics, `ollama:<model>` and `openai:<model>` (any OpenAI-compatible server).
- File contents are only shared with a model when you pass `--share-text`.

[Unreleased]: https://github.com/victorbarrera1/tidyplan/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/victorbarrera1/tidyplan/releases/tag/v0.1.0
