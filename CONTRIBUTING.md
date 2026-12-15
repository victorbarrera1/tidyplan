# Contributing to tidyplan

Thanks for helping! tidyplan touches people's files, so it aims to stay small, dependency-free and
easy to audit: anyone should be able to read every line that moves a file.

## Set up

```bash
git clone https://github.com/victorbarrera1/tidyplan
cd tidyplan
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e . ruff
python -m unittest discover -s tests -t .
ruff check src tests scripts
```

tidyplan needs Python 3.11 or newer and has **no runtime dependencies**. Please keep it that way: use
the standard library, or open an issue first if you think a dependency is worth it.

To record the demo again: `uv run --with pillow python scripts/demo_gif.py`.

## Safety rules for code that moves files

Every change to `src/tidyplan/journal.py` must keep these true, with a test:

- files are moved, never deleted or overwritten;
- every destination stays inside the organized folder;
- the journal is written before and after each move;
- `undo` never overwrites a file either, and leaves alone what the user changed since.

## Branches

We use git flow:

- `main` holds released versions only. Every release is tagged `vX.Y.Z`.
- `develop` is where the next version comes together.
- Work on a `feature/<short-name>` branch created from `develop`, and open your pull request against
  `develop`.
- Releases go through `release/X.Y.Z`, are merged into `main` and back into `develop`.
- Urgent fixes for a release go through `hotfix/X.Y.Z` from `main`.

Branches are merged with `--no-ff` so the history shows each feature as one unit.

## Commits

One topic per commit: a fix, a feature, a test, a doc change or a formatting change. If the message
needs "and" to describe two things, make two commits.

Messages follow [Conventional Commits](https://www.conventionalcommits.org/):

```
type(scope): what changes
```

Types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`, `ci`. The maintainer writes messages in
Spanish (`feat(reglas): agrega condición por tamaño`); English is welcome too.

## Pull requests

- Link an issue for anything bigger than a typo, so we can agree on the approach first.
- Add a test that fails without your change. Tests must pass on Linux, macOS and Windows.
- Add a line under **Unreleased** in `CHANGELOG.md` if users will notice the change.
- Never commit real file names or folders from your own computer in tests or issues.

## Good first contributions

- More topic words and file types for the `builtin` model, especially in other languages
  (`src/tidyplan/models.py`).
- New rule conditions, such as "name starts with" or a date taken from the file name.
- A `--watch` mode that plans new files as they arrive (still asking before moving).

## Code of conduct

Be kind and assume good intent. Harassment of any kind is not tolerated; the maintainer may remove
comments or block accounts that break this rule.
