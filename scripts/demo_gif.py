"""Record docs/demo.gif from real tidyplan commands.

Usage:  uv run --with pillow python scripts/demo_gif.py

Every command really runs in a temporary "Downloads" folder, and its real output is drawn
into an animated terminal.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FILES = ["factura-noviembre.pdf", "Screenshot 2026-12-01.png", "calculo-guia-3.pdf", "setup.exe", "song.mp3",
         "holiday.jpg", "mystery.xyz"]
STEPS = [
    "ls",
    "tidyplan init",
    "tidyplan plan",
    "tidyplan apply --yes",
    "mkdir Uni && mv Documents/PDF/calculo-guia-3.pdf Uni/   # I prefer it here",
    "tidyplan learn --write",
    "tidyplan where factura",
    "tidyplan undo",
]

WIDTH, HEIGHT = 1100, 600
MARGIN, LINE, SIZE = 22, 22, 16
ROWS = (HEIGHT - 2 * MARGIN - 28) // LINE
BG, FG, PROMPT, DIM, BAR = (22, 24, 30), (228, 230, 236), (110, 207, 151), (140, 146, 160), (40, 43, 52)
ACCENT, WARN = (125, 180, 250), (240, 190, 110)
FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/Library/Fonts/Menlo.ttc",
    "C:/Windows/Fonts/consola.ttf",
]


def font() -> ImageFont.FreeTypeFont:
    for path in FONTS:
        if Path(path).exists():
            return ImageFont.truetype(path, SIZE)
    return ImageFont.load_default()


def run_all(workdir: Path) -> list[tuple[str, list[str]]]:
    marker = "__TIDYPLAN_STEP__"
    script = ["set +e", f"export PATH={Path(sys.executable).parent}:$PATH"]
    for step in STEPS:
        script.append(step + " 2>&1")
        script.append(f"echo {marker}")
    env = {**os.environ, "TIDYPLAN_HOME": str(workdir.parent / "home"), "PYTHONUTF8": "1", "COLUMNS": "100"}
    out = subprocess.run(["bash", "-c", "\n".join(script)], cwd=workdir, env=env,
                         capture_output=True, text=True, timeout=60).stdout
    chunks = out.split(marker + "\n")
    return [(step, chunk.rstrip("\n").replace(str(workdir), "~/Downloads").splitlines())
            for step, chunk in zip(STEPS, chunks, strict=False)]


def color(line: str):
    stripped = line.strip()
    if stripped.endswith("/") or "/  (" in line:
        return ACCENT
    if stripped.startswith(("Stays where", "left ", "skipped")) or "Learned" in line:
        return WARN
    if line.startswith(("Moved", "Put ", "Drafted", "Added")):
        return PROMPT
    if line.startswith(("Nothing has moved", "Review", "Changed your mind", "To do it", "Files are only")):
        return DIM
    return FG


def frame(lines: list[str], fnt, cursor: bool) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, WIDTH, 28], fill=BAR)
    for i, c in enumerate([(237, 106, 94), (245, 191, 79), (98, 197, 84)]):
        draw.ellipse([14 + i * 20, 9, 26 + i * 20, 21], fill=c)
    draw.text((WIDTH // 2 - 230, 6), "tidyplan: review the plan, apply it, undo it", fill=DIM, font=fnt)
    shown = lines[-ROWS:]
    y = 28 + MARGIN
    for line in shown:
        if line.startswith("$ "):
            draw.text((MARGIN, y), "~/Downloads $", fill=PROMPT, font=fnt)
            cmd, _, comment = line[2:].partition("   #")
            x = MARGIN + int(fnt.getlength("~/Downloads $ "))
            draw.text((x, y), cmd, fill=FG, font=fnt)
            if comment:
                draw.text((x + int(fnt.getlength(cmd + "   ")), y), "#" + comment, fill=DIM, font=fnt)
        else:
            draw.text((MARGIN, y), line, fill=color(line), font=fnt)
        y += LINE
    if cursor:
        last = shown[-1] if shown else ""
        extra = int(fnt.getlength("~/Downloads ")) if last.startswith("$ ") else 0
        x = MARGIN + extra + int(fnt.getlength(last)) + 2
        draw.rectangle([x, y - LINE + 3, x + 9, y - 3], fill=FG)
    return img


def wrap(line: str, width: int = 104) -> list[str]:
    indent = len(line) - len(line.lstrip())
    return textwrap.wrap(line, width, subsequent_indent=" " * (indent + 2), drop_whitespace=False) or [line]


def main() -> int:
    fnt = font()
    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp) / "Downloads"
        workdir.mkdir()
        old = 1_764_547_200  # 2025-12-01
        for name in FILES:
            path = workdir / name
            path.write_text(f"demo file {name}\n", encoding="utf-8")
            os.utime(path, (old, old))
        results = run_all(workdir)
    frames, durations, screen = [], [], []
    for step, output in results:
        prefix = "$ "
        screen.append(prefix)
        for i in range(0, len(step) + 1, 5):
            screen[-1] = prefix + step[:i]
            frames.append(frame(screen, fnt, True))
            durations.append(35)
        screen[-1] = prefix + step
        frames.append(frame(screen, fnt, True))
        durations.append(350)
        for line in output:
            screen.extend(wrap(line))
        frames.append(frame(screen, fnt, False))
        durations.append(min(4200, 1200 + 110 * len(output)) if output else 500)
        screen.append("")
    durations[-1] = 5000
    target = ROOT / "docs" / "demo.gif"
    frames[0].save(target, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True)
    print(f"wrote {target} ({target.stat().st_size // 1024} KB, {len(frames)} frames)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
