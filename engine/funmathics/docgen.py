"""Write a complete, human-readable record of how a video was made: docs/videos/<id>.md.

Every rendered video gets one. It lists all the text (narration, captions, on-screen equations), every
visual action, the narrator (engine, voice, settings), the music and sound, the full lesson file, and the
exact code that produced it: each source file with its git blob id at the commit used, plus the command to
rebuild the same video.
"""
from __future__ import annotations

import json
import subprocess
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs" / "videos"

# the code that turns a lesson into a video, in pipeline order
PIPELINE = [
    ("funmathics/cli.py", "command line: narration, timeline, mix, Blender, encode"),
    ("funmathics/themes.py", "theme + space setting: colours, fonts, camera, voice, music style"),
    ("funmathics/tts.py", "narration: engine choice, caching, timing"),
    ("funmathics/choreo.py", "lesson beats -> timed cues (when every text and visual appears)"),
    ("funmathics/visuals.py", "free-form 3D visuals: shapes, liquids, charts, curves, surfaces, dots"),
    ("funmathics/synth.py", "music and sound effects, synthesized in code"),
    ("funmathics/mix.py", "voice + music + effects mix"),
    ("blender/render_lesson.py", "3D scene, camera, HUD text, per-frame animation"),
    ("blender/space_scenes.py", "space settings (planets, ground, props)"),
    ("blender/objects.py", "builds and animates the free-form visuals"),
    ("blender/post.py", "bloom, vignette, rim light, ground relief"),
]
WORKERS = {"qwen": ("funmathics/qwen_worker.py", "Qwen3-TTS narration worker (Whisper-checked takes)"),
           "pocket": ("funmathics/pocket_worker.py", "Kyutai Pocket TTS narration worker (Whisper-checked takes)")}


def _git(*args) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return ""


def _fmt_action(verb: str, params) -> str:
    if not isinstance(params, dict):
        return f"`{verb}`"
    p = {k: v for k, v in params.items()}
    if verb == "hud":
        return f"text ({p.get('style', 'caption')}): “{p.get('text', '')}”" + (f" at {p['at']}" if "at" in p else "")
    short = ", ".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in p.items())
    return f"`{verb}` {short}"


def write(lesson_path: Path, meta: dict, timeline: dict, theme: dict, video: Path | None = None) -> Path:
    lesson_text = Path(lesson_path).read_text()
    lesson = yaml.safe_load(lesson_text)
    lid = meta["id"]
    commit = _git("rev-parse", "HEAD")
    dirty = bool(_git("status", "--porcelain", "--", "funmathics", "blender", str(Path(lesson_path))))
    voice = theme.get("voice", "")
    engine = meta.get("engine", "")
    lines = [
        f"# {lesson['title']}",
        "",
        f"*{lesson.get('description', '')}*",
        "",
        "| | |",
        "|---|---|",
        f"| Video | `out/{lid}.mp4` ({timeline['duration']:.1f} s, 1080×1920, 30 fps) |",
        f"| Lesson file | [`{Path(lesson_path).as_posix()}`](../../{Path(lesson_path).as_posix()}) |",
        f"| Audience | {lesson.get('audience', 'kids')} |",
        f"| Theme / setting | {theme.get('name')} / {theme.get('setting', '—')} |",
        f"| Narrator | {engine} · `{voice}` · speed {theme.get('speed')}"
        + (f" · temperature {meta['temperature']}" if meta.get("temperature") else "") + " |",
        f"| Music | {theme.get('music', {}).get('style', '')} · seed {theme.get('music', {}).get('seed', 0)} |",
        f"| Rendered | {datetime.now():%Y-%m-%d %H:%M} from commit `{commit[:10]}`"
        + (" (with uncommitted changes)" if dirty else "") + " |",
        "",
        "## Script, beat by beat",
        "",
        "Times are when each beat starts in the finished video. Everything on screen is listed under its beat.",
        "",
    ]
    for i, (beat, (t0, t1)) in enumerate(zip(lesson["beats"], timeline["beats"])):
        lines.append(f"### {i + 1}. {t0:5.1f} s – {t1:5.1f} s")
        lines.append("")
        lines.append(f"> {beat['say']}")
        lines.append("")
        if beat.get("caption"):
            lines.append(f"- caption: “{beat['caption']}”")
        for act in beat.get("show", []) or []:
            verb, params = next(iter(act.items()))
            lines.append(f"- {_fmt_action(verb, params)}")
        if beat.get("pause"):
            lines.append(f"- pause {beat['pause']} s")
        lines.append("")
    effects = sorted({e["name"] for e in timeline.get("sfx", [])})
    lines += [
        "## Sound",
        "",
        f"Narration: {len(lesson['beats'])} lines, each generated separately and checked by speech recognition "
        "before use. Music and sound effects are synthesized in code (`funmathics/synth.py`), no samples. "
        f"Effects used: {', '.join(effects) or 'none'}.",
        "",
        "## The code that made it",
        "",
        f"Commit `{commit}`. Each file below is listed with its git blob id at that commit.",
        "",
        "| File | Role | Blob |",
        "|---|---|---|",
    ]
    files = list(PIPELINE)
    if engine in WORKERS:
        files.insert(3, WORKERS[engine])
    for path, role in files:
        blob = _git("rev-parse", f"HEAD:{path}")
        lines.append(f"| [`{path}`](../../{path}) | {role} | `{blob[:10] or 'uncommitted'}` |")
    lines += [
        "",
        "Rebuild this exact video:",
        "",
        "```sh",
        f"git checkout {commit[:10]}",
        f"uv run funmathics render {Path(lesson_path).as_posix()}",
        "```",
        "",
        "## Full lesson file",
        "",
        "```yaml",
        lesson_text.rstrip(),
        "```",
        "",
    ]
    DOCS.mkdir(parents=True, exist_ok=True)
    out = DOCS / f"{lid}.md"
    out.write_text("\n".join(lines))
    _index()
    return out


def _index():
    rows = []
    for p in sorted(DOCS.glob("*.md")):
        if p.name == "README.md":
            continue
        first = p.read_text().splitlines()[0].lstrip("# ")
        rows.append(f"- [{first}]({p.name})")
    (DOCS / "README.md").write_text("# Video records\n\nOne page per rendered video: every line of text, "
                                    "every visual, the narrator, and the code that made it.\n\n"
                                    + "\n".join(rows) + "\n")


EXPLAINER_CODE = [
    ("funmathics/explain.py", "pipeline: narration, timing, Manim render, mix, encode"),
    ("explainers/kit.py", "shared look: background, glow, captions, header, physics parts, follow card"),
    ("funmathics/tts.py", "narration: engine choice, caching, timing"),
    ("funmathics/pocket_worker.py", "Kyutai Pocket TTS narration worker (Whisper-checked takes)"),
    ("funmathics/synth.py", "music and sound effects, synthesized in code"),
    ("funmathics/mix.py", "voice + music + effects mix"),
]


def write_explainer(path: Path, spec: dict, tl: dict, meta: dict) -> Path:
    """Record for a 2D explainer: script with timings, narrator, music, code (scene source in full)."""
    path = Path(path)
    rel = path.relative_to(ROOT).as_posix()
    scene = path.with_suffix(".py")
    srel = scene.relative_to(ROOT).as_posix()
    commit = _git("rev-parse", "HEAD")
    dirty = bool(_git("status", "--porcelain", "--", "funmathics", "explainers"))
    lines = [
        f"# {spec['title']}", "", f"*{spec.get('description', '')}*", "",
        "| | |", "|---|---|",
        f"| Video | `out/{spec['id']}.mp4` ({tl['duration']:.1f} s, 1080×1920, 30 fps, 2D animation) |",
        f"| Script | [`{rel}`](../../{rel}) |",
        f"| Animation | [`{srel}`](../../{srel}) (Manim Community 0.19.2) |",
        f"| Narrator | {meta.get('engine')} · `{spec['voice']}` · speed {spec['speed']} |",
        f"| Music | {spec['music'].get('style')} · seed {spec['music'].get('seed', 0)} |",
        f"| Rendered | {datetime.now():%Y-%m-%d %H:%M} from commit `{commit[:10]}`"
        + (" (with uncommitted changes)" if dirty else "") + " |",
        "", "## Script", "",
        "Times are when each sentence starts in the finished video. Captions show the same words, lit up as "
        "they are spoken.", "",
    ]
    for i, (b, t) in enumerate(zip(spec["beats"], tl["beats"])):
        lines.append(f"{i + 1}. **{t['t0']:5.1f} s** {b['say']}")
        for fx in b.get("sfx", []) or []:
            lines.append(f"   - sound: {fx['name']} at {fx.get('at', 0)}")
    lines += ["", "## The code that made it", "", f"Commit `{commit}`.", "",
              "| File | Role | Blob |", "|---|---|---|",
              f"| [`{srel}`](../../{srel}) | this video's animation | `{_git('rev-parse', f'HEAD:{srel}')[:10] or 'uncommitted'}` |"]
    for p, role in EXPLAINER_CODE:
        lines.append(f"| [`{p}`](../../{p}) | {role} | `{_git('rev-parse', f'HEAD:{p}')[:10] or 'uncommitted'}` |")
    lines += ["", "Rebuild this exact video:", "", "```sh", f"git checkout {commit[:10]}",
              f"uv run funmathics explain {rel}", "```", "",
              "## Full script file", "", "```yaml", path.read_text().rstrip(), "```", "",
              "## Full animation code", "", "```python", scene.read_text().rstrip(), "```", ""]
    DOCS.mkdir(parents=True, exist_ok=True)
    out = DOCS / f"{spec['id']}.md"
    out.write_text("\n".join(lines))
    _index()
    return out
