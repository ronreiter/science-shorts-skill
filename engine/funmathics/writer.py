"""Write lesson YAMLs with Claude from topics.yaml, validated against what the renderer can draw.

  uv run funmathics write                # fill the queue (auto.write_ahead) from topics.yaml
  uv run funmathics write --limit 20     # write the next 20 topics
  uv run funmathics check lessons/x.yaml # validate a hand-written lesson
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from .choreo import LessonError, build_timeline, resolve_at
from .config import LESSONS, ROOT

MODEL = "claude-opus-5-6"
VERBS = {"hud", "glass_box", "blocks", "edge", "flash", "camera", "confetti", "sfx", "clear", "follow_me",
         "shape", "fill", "move", "fade", "remove", "bars", "curve", "surface", "dots", "line", "label"}
HUD_STYLES = {"question", "caption", "big", "equation", "small"}
CAMERAS = {"swoop", "wide", "close", "high", "front", "top", "orbit"}
SFX = {"pop", "pop_big", "whoosh", "swish", "ding", "chime", "boing", "thud", "sparkle", "tada", "click", "blip", "pour"}


# ----------------------------------------------------------------- validation


def _tokens(text: str) -> list[list]:
    words = re.findall(r"[A-Za-z']+", text)
    return [[w, i * 0.3, i * 0.3 + 0.25] for i, w in enumerate(words)]


def validate(lesson: dict) -> list[str]:
    errs = []
    for k in ("id", "title", "description", "tags", "beats"):
        if not lesson.get(k):
            errs.append(f"missing top-level '{k}'")
    if errs:
        return errs
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", str(lesson["id"])):
        errs.append("id must be lowercase-kebab-case")
    if lesson.get("audience", "kids") not in ("kids", "teens"):
        errs.append("audience must be kids or teens")
    grid = (lesson.get("scene") or {}).get("grid", [3, 3, 3])
    if len(grid) != 3 or not all(isinstance(g, int) and 1 <= g <= 6 for g in grid):
        errs.append("scene.grid must be three integers between 1 and 6")
    beats = lesson["beats"]
    teens = lesson.get("audience", "kids") == "teens"
    max_beats, max_secs = (20, 85) if teens else (16, 58)
    if not 6 <= len(beats) <= max_beats:
        errs.append(f"use 6-{max_beats} beats (got {len(beats)})")
    first = [a for a in beats[0].get("show", []) if "hud" in a]
    if not first or first[0]["hud"].get("style") != "question":
        errs.append("the first beat must show the question with hud style: question")
    if not any("follow_me" in a for a in beats[-1].get("show", [])):
        errs.append("the last beat must contain follow_me")
    n_words = 0
    for bi, b in enumerate(beats):
        say = b.get("say", "")
        if not say:
            errs.append(f"beat {bi}: missing say")
            continue
        n_words += len(say.split())
        if re.search(r"\b\d+\b", say):
            errs.append(f"beat {bi}: spell numbers out as words in 'say' ({say!r})")
        words = _tokens(say)
        for act in b.get("show", []) or []:
            if not isinstance(act, dict) or len(act) != 1:
                errs.append(f"beat {bi}: each action must be a single-key mapping: {act}")
                continue
            verb, params = next(iter(act.items()))
            params = params or {}
            if verb not in VERBS:
                errs.append(f"beat {bi}: unknown action {verb!r}")
                continue
            if "at" in params:
                try:
                    resolve_at(params["at"], words, bi)
                except LessonError as e:
                    errs.append(str(e))
            if verb == "hud" and params.get("style", "caption") not in HUD_STYLES:
                errs.append(f"beat {bi}: hud style must be one of {sorted(HUD_STYLES)}")
            if verb == "camera" and params.get("preset", "wide") not in CAMERAS:
                errs.append(f"beat {bi}: camera preset must be one of {sorted(CAMERAS)}")
            if verb == "sfx" and params.get("name") not in SFX:
                errs.append(f"beat {bi}: sfx name must be one of {sorted(SFX)}")
            if verb == "edge" and params.get("axis") not in ("x", "y", "z"):
                errs.append(f"beat {bi}: edge axis must be x, y or z")
            if verb == "blocks":
                for ax, g in zip("xyz", grid):
                    r = params.get(ax, [0, g])
                    if not (isinstance(r, list) and len(r) == 2 and 0 <= r[0] < r[1] <= g):
                        errs.append(f"beat {bi}: blocks {ax} range {r} must be [from, to] within 0..{g}")
    gap = float((lesson.get("pacing") or {}).get("gap", 0.35))
    est = n_words / (2.5 * float(lesson.get("speed", 1.0))) + len(beats) * (0.1 + gap)
    if est > max_secs:
        errs.append(f"too long: about {est:.0f}s; keep it under {max_secs - 3}s")
    if not errs:
        try:
            build_timeline(lesson, [max(0.6, len(_tokens(b['say'])) * 0.3) for b in beats],
                           words=[_tokens(b["say"]) for b in beats])
        except Exception as e:  # noqa: BLE001
            errs.append(f"timeline error: {e}")
    return errs


# ----------------------------------------------------------------- generation

GUIDE = """You write scripts for FunMathics, a channel of 30-50 second vertical math videos.
Each video is rendered automatically from a YAML "lesson" by a 3D engine that can ONLY draw what the
action vocabulary below describes: one grid of toy blocks inside an optional glass box, measuring
lines along its edges, big on-screen text, camera moves, confetti and sound effects. Pick a way to
teach the topic that these visuals can show well (arrays of blocks, layers, counting, area, volume,
multiplication, squares and cubes, factors, place value with rows...). If a topic truly cannot be
shown with blocks, teach the closest block-friendly idea and keep the title honest.

Hard rules:
- Beat 1 asks the topic's question, shown with hud style: question (the title is that question).
- The last beat is the follow ask with `follow_me: {}`; say something like "Follow for more fun math!"
  (kids) or "Follow for more math that actually makes sense." (teens).
- 8-13 beats, one short sentence each (3-12 words), under 50 seconds in total.
- Spell every number out as words in `say` ("twenty four"), but use digits in on-screen text.
- Use `at: "@word"` anchors so visuals land on the spoken word; the word must appear in that beat's say.
- scene.grid is [x, y, z], each 1-5. Block ranges are half-open [from, to] cell indices inside the grid.
- Captions 2-5 words; wrap key words in *stars* to highlight them.
- Kids: warm, simple, excited, concrete ("little blocks"). Teens/adults: crisp, no baby talk,
  proper terms (area, units², exponents), a satisfying "aha".
- Output ONLY the YAML document in a ```yaml fenced block. Include: id, audience, title, description
  (1-2 sentences), tags (5-8), music: {seed: <0-9>}, scene: {grid: [...]}, beats.
"""


def _system() -> str:
    fmt = (ROOT / "docs" / "LESSON_FORMAT.md").read_text()
    ex_kids = (LESSONS / "volume-of-a-cube.yaml").read_text()
    ex_teen = (LESSONS / "volume-of-a-cube-teen.yaml").read_text()
    return (f"{GUIDE}\n\n<lesson_format>\n{fmt}\n</lesson_format>\n\n"
            f"<example audience=\"kids\">\n{ex_kids}\n</example>\n\n<example audience=\"teens\">\n{ex_teen}\n</example>")


def _extract_yaml(text: str) -> str:
    m = re.search(r"```(?:yaml)?\s*\n(.*?)```", text, re.S)
    return m.group(1) if m else text


def write_lesson(topic: dict, client=None) -> Path:
    import anthropic

    client = client or anthropic.Anthropic()
    tid = topic["id"]
    audience = topic.get("audience", "kids")
    ask = (f"Write the lesson.\nid: {tid}\naudience: {audience}\ntopic: {topic['topic']}\n"
           + (f"notes: {topic['notes']}\n" if topic.get("notes") else "")
           + (f"theme: {topic['theme']} (add `theme: {topic['theme']}` at top level)\n" if topic.get("theme") else ""))
    messages = [{"role": "user", "content": ask}]
    system = [{"type": "text", "text": _system(), "cache_control": {"type": "ephemeral"}}]
    for attempt in range(3):
        resp = client.beta.messages.create(
            model=MODEL, max_tokens=16000, system=system, messages=messages,
            thinking={"type": "adaptive"}, output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
        if resp.stop_reason == "refusal":
            raise RuntimeError(f"{tid}: model declined the topic")
        text = "".join(b.text for b in resp.content if b.type == "text")
        try:
            lesson = yaml.safe_load(_extract_yaml(text))
            errs = validate(lesson) if isinstance(lesson, dict) else ["output is not a YAML mapping"]
        except yaml.YAMLError as e:
            lesson, errs = None, [f"invalid YAML: {e}"]
        if lesson and not errs:
            lesson["id"] = tid
            lesson["audience"] = audience
            path = LESSONS / f"{tid}.yaml"
            path.write_text(f"# Written by Claude ({MODEL}) from topics.yaml - review before publishing if you like.\n"
                            + yaml.safe_dump(lesson, sort_keys=False, allow_unicode=True, width=110))
            return path
        print(f"[write] {tid}: attempt {attempt + 1} invalid: {errs[:4]}")
        messages.append({"role": "assistant", "content": resp.content})
        messages.append({"role": "user", "content": "That lesson fails validation:\n- " + "\n- ".join(errs)
                         + "\nFix every problem and output the complete corrected YAML."})
    raise RuntimeError(f"{tid}: could not produce a valid lesson")


def load_topics(path: Path | None = None) -> list[dict]:
    """All topics in plan order, with file defaults applied and their category attached."""
    path = path or ROOT / "topics.yaml"
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text()) or {}
    defaults = data.get("defaults", {})
    out = [{**defaults, **t} for t in data.get("topics", [])]
    for cat, items in (data.get("categories") or {}).items():
        out += [{**defaults, "category": cat, **t} for t in items or []]
    return out


def pending_topics(path: Path | None = None) -> list[dict]:
    """Topics to write next: not written yet, not held/rejected, and drawable with today's scene."""
    return [t for t in load_topics(path)
            if not (LESSONS / f"{t['id']}.yaml").exists()
            and t.get("status", "proposed") not in ("hold", "rejected")
            and t.get("visual", "blocks") == "blocks"]


def write(limit: int, path: Path | None = None) -> list[Path]:
    import anthropic

    client = anthropic.Anthropic()
    done = []
    for t in pending_topics(path)[:limit]:
        print(f"[write] {t['id']} ({t.get('audience', 'kids')}): {t['topic']}")
        try:
            done.append(write_lesson(t, client))
            print(f"[write] -> {done[-1]}")
        except anthropic.APIStatusError as e:
            print(f"[write] API error for {t['id']}: {e.status_code} {e.message}")
            if e.status_code in (401, 403):
                break
        except anthropic.APIConnectionError as e:
            print(f"[write] network error: {e}")
            break
        except RuntimeError as e:
            print(f"[write] {e}")
    return done
