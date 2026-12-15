# tidyplan

**Organize a messy folder with AI you can check first and undo in one command.** A model drafts
plain rules from your file names, you read the plan, tidyplan moves the files with a journal, and
`tidyplan undo` puts every one of them back. It runs offline by default, with no dependencies.

[![ci](https://github.com/victorbarrera1/tidyplan/actions/workflows/ci.yml/badge.svg)](https://github.com/victorbarrera1/tidyplan/actions/workflows/ci.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![python](https://img.shields.io/badge/python-3.11%2B-blue)
![dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)
![platforms](https://img.shields.io/badge/platforms-Linux%20%7C%20macOS%20%7C%20Windows-lightgrey)

![tidyplan sorting a Downloads folder, learning from a correction and undoing it](docs/demo.gif)

```bash
uvx tidyplan init ~/Downloads && uvx tidyplan plan ~/Downloads
```

## Why

AI file organizers are great until one moves 4,000 files somewhere you can't find. People who try
them keep asking for the same things:

- **to see the plan before anything moves**, and to change it;
- **to undo the whole batch**, not file by file;
- **to know why** each file went where it went, and how sure the model was;
- **to not lose the map** of where things are ("where did that invoice go?");
- **to have it learn** when they drag a file somewhere better.

tidyplan is built around those five. The trick is that the model doesn't move files: it **writes
rules**. Rules are a short TOML file you can read in a minute, fix by hand, keep, and reuse every
week without calling a model again. Only files no rule covers go to the model, one by one, and a
guess below your confidence threshold leaves the file where it is.

It is `terraform plan` / `apply` for your Downloads folder, with an undo button.

## What you get

| | |
|---|---|
| **Rules drafted for you** | `tidyplan init` looks at the names (not the contents) and writes `tidyplan.toml`: invoices, screenshots, bank statements, CVs, installers, 3D models, by type and by topic, in English and Spanish names. |
| **A plan, not a surprise** | `tidyplan plan` groups every file by destination, with the rule or the model's confidence and reason. It moves nothing. |
| **Safe moves** | Files are only moved, inside the folder you chose. Never deleted, never overwritten (`report (2).pdf`), never followed through links. Fresh or half-downloaded files wait. |
| **One-command undo** | Every run is journaled before and after each move, so even an interrupted run can be undone. Folders tidyplan made are removed again if empty. |
| **Find anything** | `tidyplan where invoice` shows where any file went, from any folder. |
| **Learns your corrections** | Drag a file somewhere else after a run, and `tidyplan learn` turns that into a rule for next time. |
| **Any model, or none** | `builtin` heuristics work offline with zero setup. Or use a local model with Ollama, or any OpenAI-compatible server with your own key. |
| **Private by default** | Models see names, sizes and ages. File contents are only shared with `--share-text`, and only the first lines of text files. |

## Install

tidyplan needs Python 3.11 or newer and nothing else.

```bash
uv tool install tidyplan      # or: pipx install tidyplan, or: pip install tidyplan
```

To try the latest code: `uvx --from git+https://github.com/victorbarrera1/tidyplan tidyplan --help`.

## Usage

```bash
cd ~/Downloads
tidyplan init            # draft tidyplan.toml from the files that are here
tidyplan plan            # show what would move and why; nothing moves
tidyplan apply           # do it (asks first; --yes to skip the question)
tidyplan undo            # put every file of the last run back
```

Every command takes the folder as an argument too: `tidyplan plan ~/Desktop`.

| Command | What it does |
|---|---|
| `tidyplan init [folder]` | Drafts `tidyplan.toml`. `--model` picks the model, `--overwrite` replaces a file you already have. |
| `tidyplan plan [folder]` | Builds and saves the plan. `--no-model` uses rules only, `--json` prints it for scripts, `-v` lists skipped files. |
| `tidyplan apply [folder]` | Carries out the saved plan. Files that changed since the plan are skipped. |
| `tidyplan undo [folder]` | Reverts the last run, or `--run <id>` from `tidyplan log`. Files you moved or edited since are left alone and listed. |
| `tidyplan log [folder]` | Lists past runs. |
| `tidyplan where <text>` | Finds moved files whose old or new name contains the text. `--dir` limits it to one folder. |
| `tidyplan learn [folder]` | Shows files you moved by hand after a run and the rules they suggest. `--write` adds them on top of your rules. |

A typical plan:

```text
Plan for /home/ana/Downloads: 6 to move into 6 folders, 1 to keep.

  Documents/Invoices/2025/  (1)
    factura-noviembre.pdf                      rule "Invoices and receipts"

  Images/Screenshots/2025/  (1)
    Screenshot 2026-12-01.png                  rule "Screenshots"

  Notes/  (1)
    meeting.md                                 model 0.91: markdown meeting notes

  Stays where it is:
    mystery.xyz                                not sure enough (0.40 < 0.70): could be anything
```

## Rules

`tidyplan.toml` lives in the folder it organizes. Rules are tried from the top and the first match
wins. Inside a rule every condition must hold; inside a list any item may match.

```toml
[settings]
min_age_seconds = 60     # leave files touched in the last minute (still downloading?)
confidence = 0.7         # a model guess below this keeps the file where it is
include_hidden = false

[[rule]]
name = "Invoices and receipts"
dest = "Documents/Invoices/{year}"
extensions = ["pdf", "xml"]
name_contains = ["factura", "boleta", "invoice", "receipt"]

[[rule]]
name = "Big old videos"
dest = "Archive/Videos"
extensions = ["mp4", "mov"]
min_size = "500MB"
older_than_days = 90
```

| Key | Meaning |
|---|---|
| `name` | A unique label, shown in the plan. |
| `dest` | A folder inside the organized one, with `/`. Placeholders: `{year}`, `{month}`, `{day}` (from the file's modified date) and `{ext}`. Absolute paths and `..` are refused. |
| `extensions` | File types, without the dot. |
| `name_contains` | Words in the file name, case-insensitive. |
| `name_regex` | A regular expression for the name. |
| `min_size`, `max_size` | Bytes, or text like `"10MB"`. |
| `older_than_days`, `newer_than_days` | Age from the modified date. |
| `learned` | Set by `tidyplan learn`, so you can tell those rules apart. |

A fuller example is in [examples/tidyplan.toml](examples/tidyplan.toml). A rule must have at least one of `extensions`, `name_contains` or `name_regex`, so no rule can
sweep up everything by accident.

## Models

| `--model` | Runs where | Setup |
|---|---|---|
| `builtin` (default) | Your computer, no AI | Nothing. Topic words in English and Spanish plus over 100 file types. |
| `ollama:<model>` | Your computer | [Ollama](https://ollama.com) running, e.g. `ollama pull qwen2.5:3b` then `--model ollama:qwen2.5:3b`. `OLLAMA_HOST` is respected. |
| `openai:<model>` | Any OpenAI-compatible API | `TIDYPLAN_API_KEY` (or `OPENAI_API_KEY`), and `TIDYPLAN_BASE_URL` for LM Studio, vLLM, OpenRouter, Groq... |

Set a default with `TIDYPLAN_MODEL=ollama:qwen2.5:3b`. Whatever the model answers, every rule and
every folder is checked again before use: an unsafe path is dropped, never followed.

## Where things are kept

| What | Where |
|---|---|
| Rules | `<folder>/tidyplan.toml` (or `--rules path`) |
| Saved plan and run journals | `<folder>/.tidyplan/` |
| History for `tidyplan where` | `~/.local/share/tidyplan`, `~/Library/Application Support/tidyplan` or `%LOCALAPPDATA%\tidyplan` (`TIDYPLAN_HOME` overrides it) |

Only files directly inside the folder are considered. Folders you already made are your
organization, so tidyplan never reaches into them.

## How it compares

| | tidyplan | [organize](https://github.com/tfeldmann/organize) | [LlamaFS](https://github.com/iyaja/llama-fs) | [Local File Organizer](https://pypi.org/project/local-file-organizer/) |
|---|---|---|---|---|
| Rules you can read and edit | yes, drafted for you | yes, written by hand | no | yes |
| AI | optional, local or your key | no | yes (Groq or Ollama) | yes (Ollama) |
| Preview before moving | yes | yes (`sim`) | in the app | yes |
| Undo a whole run | yes, journaled | no | no | last run |
| Find where a file went | yes | no | no | no |
| Learns from your corrections | yes, as rules | no | watches renames | no |
| Dependencies | none | several | Electron + Python | many |

They are all good projects; organize in particular inspired the rule format. tidyplan focuses on
the trust part: small, reviewable, reversible.

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the setup, the git
flow and the commit style, and [SECURITY.md](SECURITY.md) to report a problem privately.

```bash
git clone https://github.com/victorbarrera1/tidyplan && cd tidyplan
pip install -e . ruff
python -m unittest discover -s tests -t . && ruff check src tests scripts
```

## License

[MIT](LICENSE) © 2026 Víctor Barrera
