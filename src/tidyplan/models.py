"""Models that draft rules and sort the files no rule covers.

``builtin`` is a deterministic, offline heuristic: it needs no download and sends nothing
anywhere. ``ollama:<model>`` talks to a local Ollama server. ``openai:<model>`` talks to the
OpenAI API or any compatible server (LM Studio, vLLM, OpenRouter, Groq) with your own key.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass

from tidyplan.rules import Rule, RuleError, check_dest, extension, rule_from_dict

# (rule name, destination, extensions)
CATEGORIES: list[tuple[str, str, tuple[str, ...]]] = [
    ("Images", "Images", ("jpg", "jpeg", "png", "gif", "webp", "heic", "heif", "bmp", "tif", "tiff", "svg", "raw",
                          "cr2", "nef", "avif")),
    ("Videos", "Videos", ("mp4", "mov", "mkv", "avi", "webm", "m4v", "wmv")),
    ("Audio", "Audio", ("mp3", "wav", "flac", "m4a", "aac", "ogg", "opus", "aiff")),
    ("PDFs", "Documents/PDF", ("pdf",)),
    ("Documents", "Documents", ("doc", "docx", "odt", "rtf", "pages", "txt", "md")),
    ("Spreadsheets", "Documents/Spreadsheets", ("xls", "xlsx", "ods", "csv", "numbers", "tsv")),
    ("Presentations", "Documents/Presentations", ("ppt", "pptx", "odp", "key")),
    ("Ebooks", "Books", ("epub", "mobi", "azw3", "djvu")),
    ("Archives", "Archives", ("zip", "rar", "7z", "tar", "gz", "tgz", "bz2", "xz")),
    ("Installers", "Installers", ("dmg", "pkg", "exe", "msi", "deb", "rpm", "appimage", "apk")),
    ("Code", "Code", ("py", "js", "ts", "java", "c", "cpp", "h", "go", "rs", "rb", "php", "ipynb", "sh", "sql",
                      "html", "css", "json", "yaml", "yml", "xml", "toml")),
    ("3D models", "3D", ("stl", "obj", "3mf", "step", "stp", "gcode", "blend", "fbx", "glb", "gltf")),
    ("Fonts", "Fonts", ("ttf", "otf", "woff", "woff2")),
    ("Calendar and contacts", "Documents/Calendar", ("ics", "vcf")),
    ("Torrents", "Archives/Torrents", ("torrent",)),
]

# (rule name, destination, words, extensions it applies to or () for any)
TOPICS: list[tuple[str, str, tuple[str, ...], tuple[str, ...]]] = [
    ("Screenshots", "Images/Screenshots/{year}", ("screenshot", "screen shot", "captura", "pantallazo", "scrnli"),
     ("png", "jpg", "jpeg", "heic", "webp")),
    ("Invoices and receipts", "Documents/Invoices/{year}",
     ("invoice", "receipt", "factura", "boleta", "recibo", "rechnung", "fattura", "nota fiscal"), ("pdf", "png", "jpg",
                                                                                                    "jpeg", "xml")),
    ("Bank statements", "Documents/Bank/{year}", ("statement", "cartola", "extracto", "kontoauszug"), ("pdf", "csv",
                                                                                                         "xlsx")),
    ("CVs and resumes", "Documents/CV", ("resume", "curriculum", "cv_", "cv-", "cv ", "lebenslauf"), ("pdf", "doc",
                                                                                                         "docx")),
    ("Contracts", "Documents/Contracts", ("contract", "contrato", "agreement", "nda"), ("pdf", "doc", "docx")),
    ("Tickets and bookings", "Documents/Travel", ("boarding", "ticket", "itinerary", "booking", "reserva",
                                                  "pasaje"), ("pdf", "png", "jpg", "pkpass")),
]

EXT_TO_CATEGORY = {ext: (name, dest) for name, dest, exts in CATEGORIES for ext in exts}


class ModelError(RuntimeError):
    """The model could not be reached or answered something unusable."""


@dataclass
class Guess:
    rel: str
    dest: str | None
    confidence: float
    reason: str


@dataclass
class Sample:
    """What a model may see about a file: the name, size and age, and text only if allowed."""

    rel: str
    size: int
    age_days: float
    text: str = ""

    def describe(self) -> dict:
        data = {"name": self.rel, "size_kb": round(self.size / 1024, 1), "age_days": round(self.age_days, 1)}
        if self.text:
            data["first_text"] = self.text[:400]
        return data


class Model:
    name = "model"

    def propose_rules(self, samples: list[Sample]) -> list[Rule]:
        raise NotImplementedError

    def classify(self, samples: list[Sample], folders: list[str]) -> list[Guess]:
        raise NotImplementedError


class BuiltinModel(Model):
    """Offline heuristics: topic words first, then file types. Deterministic and private."""

    name = "builtin"

    def propose_rules(self, samples: list[Sample]) -> list[Rule]:
        rules: list[Rule] = []
        lowered = [(s.rel.lower(), extension(s.rel)) for s in samples]
        for name, dest, words, exts in TOPICS:
            hits = [n for n, e in lowered if (not exts or e in exts) and any(w in n for w in words)]
            if hits:
                used = sorted({w for w in words if any(w in n for n in hits)} | set(words[:3]))
                present = sorted({e for n, e in lowered if n in hits})
                rules.append(Rule(name=name, dest=dest, extensions=present or list(exts), name_contains=used))
        counts = Counter(e for _, e in lowered if e in EXT_TO_CATEGORY)
        for name, dest, exts in CATEGORIES:
            present = sorted(e for e in exts if counts.get(e))
            if present:
                rules.append(Rule(name=name, dest=dest, extensions=present))
        return rules

    def classify(self, samples: list[Sample], folders: list[str]) -> list[Guess]:
        guesses = []
        for s in samples:
            ext = extension(s.rel)
            if ext in EXT_TO_CATEGORY:
                name, dest = EXT_TO_CATEGORY[ext]
                guesses.append(Guess(s.rel, dest, 0.9, f".{ext} files are {name.lower()}"))
            else:
                guesses.append(Guess(s.rel, None, 0.0, f"no idea what a .{ext or '(no extension)'} file is"))
        return guesses


PROPOSE_PROMPT = """You organize a messy folder. Write sorting rules for the files listed below.
Return JSON only: {"rules": [{"name": str, "dest": str, "extensions": [str], "name_contains": [str]}]}
- dest is a relative folder path with "/" separators, e.g. "Documents/Invoices/{year}".
  Allowed placeholders: {year} {month} {ext}. Never use absolute paths or "..".
- Every rule needs extensions or name_contains (or both). Put specific rules (by topic words) before
  broad rules (by file type). Prefer 4 to 12 rules. Reuse common folder names (Images, Documents, ...).
- Do not invent words that are not in the file names.
Files:
"""

CLASSIFY_PROMPT = """Choose a folder for each file below. Prefer one of the existing folders:
{folders}
Return JSON only: {{"files": [{{"name": str, "folder": str or null, "confidence": number 0-1,
"reason": short str}}]}}. Use null and a low confidence when you are not sure; the file then stays where it is.
Folders are relative paths with "/" separators, never absolute, never "..".
Files:
"""


def extract_json(text: str) -> dict:
    """Pull the first JSON object out of a model's answer (code fences and chatter allowed)."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    start = text.find("{")
    if start < 0:
        raise ModelError("the model did not answer with JSON")
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[start:])
    except json.JSONDecodeError as exc:
        raise ModelError(f"the model answered with broken JSON ({exc.msg})") from exc
    if not isinstance(obj, dict):
        raise ModelError("the model answered with JSON that is not an object")
    return obj


class ChatModel(Model):
    """Shared logic for chat models: prompts, batching, and checking every answer."""

    batch = 40

    def chat(self, prompt: str) -> str:
        raise NotImplementedError

    def propose_rules(self, samples: list[Sample]) -> list[Rule]:
        listing = "\n".join(json.dumps(s.describe(), ensure_ascii=False) for s in samples[:200])
        data = extract_json(self.chat(PROPOSE_PROMPT + listing))
        rules: list[Rule] = []
        names: set[str] = set()
        for item in data.get("rules", []) if isinstance(data.get("rules"), list) else []:
            if not isinstance(item, dict):
                continue
            keep = {k: item[k] for k in ("name", "dest", "extensions", "name_contains") if k in item}
            try:
                rule = rule_from_dict(keep)
            except RuleError:
                continue  # a bad rule from the model is dropped, never trusted
            if rule.name.lower() in names:
                continue
            names.add(rule.name.lower())
            rules.append(rule)
        if not rules:
            raise ModelError("the model did not propose any usable rule")
        return rules

    def classify(self, samples: list[Sample], folders: list[str]) -> list[Guess]:
        guesses: list[Guess] = []
        for start in range(0, len(samples), self.batch):
            chunk = samples[start:start + self.batch]
            listing = "\n".join(json.dumps(s.describe(), ensure_ascii=False) for s in chunk)
            prompt = CLASSIFY_PROMPT.format(folders="\n".join(f"- {f}" for f in folders) or "- (none yet)")
            data = extract_json(self.chat(prompt + listing))
            answers = {}
            for item in data.get("files", []) if isinstance(data.get("files"), list) else []:
                if isinstance(item, dict) and isinstance(item.get("name"), str):
                    answers[item["name"]] = item
            for s in chunk:
                guesses.append(self._guess(s.rel, answers.get(s.rel)))
        return guesses

    def _guess(self, rel: str, item: dict | None) -> Guess:
        if item is None:
            return Guess(rel, None, 0.0, "the model skipped this file")
        reason = str(item.get("reason") or "")[:160]
        try:
            confidence = max(0.0, min(1.0, float(item.get("confidence", 0))))
        except (TypeError, ValueError):
            confidence = 0.0
        folder = item.get("folder")
        if not folder:
            return Guess(rel, None, confidence, reason or "the model was not sure")
        try:
            dest = check_dest(str(folder))
        except RuleError as exc:
            return Guess(rel, None, 0.0, f"the model suggested an unsafe folder ({exc})")
        return Guess(rel, dest, confidence, reason)


def _post(url: str, payload: dict, headers: dict, timeout: float) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - user-chosen endpoint
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise ModelError(f"{url} answered HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ModelError(f"could not reach {url} ({getattr(exc, 'reason', exc)})") from exc
    except json.JSONDecodeError as exc:
        raise ModelError(f"{url} did not answer with JSON") from exc


class OllamaModel(ChatModel):
    def __init__(self, model: str, host: str | None = None, timeout: float = 120) -> None:
        self.model = model
        self.name = f"ollama:{model}"
        host = host or os.environ.get("OLLAMA_HOST") or "http://localhost:11434"
        if not host.startswith(("http://", "https://")):
            host = "http://" + host
        self.host = host.rstrip("/")
        self.timeout = timeout

    def chat(self, prompt: str) -> str:
        data = _post(f"{self.host}/api/chat", {
            "model": self.model, "stream": False, "format": "json",
            "options": {"temperature": 0},
            "messages": [{"role": "user", "content": prompt}],
        }, {}, self.timeout)
        try:
            return data["message"]["content"]
        except (KeyError, TypeError) as exc:
            raise ModelError("Ollama answered in an unexpected shape") from exc


class OpenAIModel(ChatModel):
    def __init__(self, model: str, base_url: str | None = None, api_key: str | None = None,
                 timeout: float = 120) -> None:
        self.model = model
        self.name = f"openai:{model}"
        self.base_url = (base_url or os.environ.get("TIDYPLAN_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
                         or "https://api.openai.com/v1").rstrip("/")
        self.api_key = api_key or os.environ.get("TIDYPLAN_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
        self.timeout = timeout

    def chat(self, prompt: str) -> str:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        data = _post(f"{self.base_url}/chat/completions", {
            "model": self.model, "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        }, headers, self.timeout)
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelError("the server answered in an unexpected shape") from exc


def get_model(spec: str | None) -> Model:
    spec = (spec or os.environ.get("TIDYPLAN_MODEL") or "builtin").strip()
    if spec in ("builtin", "mock", "offline"):
        return BuiltinModel()
    kind, _, name = spec.partition(":")
    if kind == "ollama" and name:
        return OllamaModel(name)
    if kind == "openai" and name:
        return OpenAIModel(name)
    raise ModelError(f"unknown model {spec!r}. Use builtin, ollama:<model> or openai:<model>.")
