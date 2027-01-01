"""Turn a lesson (YAML) + narration durations into an absolute-time timeline.

The output is a plain JSON-able dict consumed by blender/render_lesson.py
(visual cues) and by funmathics.mix (sound-effect events). Keeping the
expansion here (pure Python, no bpy) means timing logic is testable and the
Blender side only has to draw primitives.
"""
from __future__ import annotations

import re
from copy import deepcopy

from . import visuals

LEAD_IN = 0.25      # silence before the first word
GAP = 0.35          # breathing room after every sentence
TAIL = 0.6          # after the last beat

DIM_COLORS = {"x": "red", "y": "blue", "z": "green"}
LAYER_COLORS = ["orange", "purple", "teal", "pink", "yellow", "lime"]


class LessonError(ValueError):
    pass


def _cells(region: dict, grid):
    xs = range(*region.get("x", [0, grid[0]]))
    ys = range(*region.get("y", [0, grid[1]]))
    zs = range(*region.get("z", [0, grid[2]]))
    order = region.get("order", "xyz")  # fastest-changing axis first
    axes = {"x": xs, "y": ys, "z": zs}
    out = []
    a, b, c = order[2], order[1], order[0]
    for i in axes[a]:
        for j in axes[b]:
            for k in axes[c]:
                cell = {a: i, b: j, c: k}
                out.append([cell["x"], cell["y"], cell["z"]])
    return out


def resolve_at(at, words: list | None, beat_index: int) -> float:
    """`at` is seconds from the start of the sentence, or "@word" / "@word+0.3" /
    "@word#2" (2nd occurrence) / "@word:end" to sync with the narration."""
    if isinstance(at, (int, float)):
        return float(at)
    m = re.fullmatch(r"@([\w']+)(?:#(\d+))?(:end)?\s*([+-]\s*[\d.]+)?", str(at).strip())
    if not m:
        raise LessonError(f"beat {beat_index}: bad 'at' value {at!r}")
    target, nth, end, delta = m.group(1).lower(), int(m.group(2) or 1), bool(m.group(3)), m.group(4)
    hits = [w for w in (words or []) if re.sub(r"[^\w']", "", w[0].lower()) == target]
    if len(hits) < nth:
        raise LessonError(f"beat {beat_index}: word {target!r} (#{nth}) not found in narration")
    t = hits[nth - 1][2 if end else 1]
    return t + (float(delta.replace(" ", "")) if delta else 0.0)


def build_timeline(lesson: dict, narration_durations: list[float], fps: int = 30,
                   width: int = 1080, height: int = 1920, words: list | None = None) -> dict:
    beats = lesson["beats"]
    if len(beats) != len(narration_durations):
        raise LessonError("one narration duration per beat is required")
    scene = lesson.get("scene", {})
    grid = scene.get("grid", [3, 3, 3])
    if "frame" in scene and "grid" not in scene:   # free-form scenes: how big the action is, for the camera
        fw, fh = scene["frame"]
        grid = [int(round(fw)), int(round(fw)), int(round(fh))]

    cues: list[dict] = []
    sfx: list[dict] = []
    voice: list[dict] = []
    open_cues: dict[str, list[dict]] = {"hud": [], "edges": [], "blocks": [], "box": []}
    objects: dict[str, dict] = {}   # free-form visuals by id (see visuals.py)
    pacing = lesson.get("pacing", {})
    gap = float(pacing.get("gap", GAP))   # grown-up lessons breathe longer between ideas
    t = float(pacing.get("lead_in", LEAD_IN))
    block_id = 0
    beat_times = []

    def close(kind: str, when: float):
        for c in open_cues[kind]:
            if c.get("t1") is None or c["t1"] > when:
                c["t1"] = when
        open_cues[kind] = []

    for bi, (beat, nd) in enumerate(zip(beats, narration_durations)):
        start = t
        end = start + nd + gap + float(beat.get("pause", 0))
        beat_times.append((start, end))
        voice.append({"t": start, "beat": bi, "dur": nd})

        actions = list(beat.get("show", []))
        if beat.get("caption"):
            actions.insert(0, {"hud": {"text": beat["caption"], "style": "caption"}})

        # HUD texts of the previous beat end when this beat starts, unless kept
        for c in list(open_cues["hud"]):
            if c.get("_until_beat", bi) <= bi:
                c["t1"] = start
                open_cues["hud"].remove(c)

        for act in actions:
            if len(act) != 1:
                raise LessonError(f"beat {bi}: each action must have exactly one verb: {act}")
            verb, params = next(iter(act.items()))
            params = dict(params or {})
            at = start + resolve_at(params.pop("at", 0.0), words[bi] if words else None, bi)
            dur = float(params.pop("dur", max(0.4, nd * 0.85 - (at - start))))

            if verb == "hud":
                style = params.get("style", "caption")
                # a new text of the same style replaces the old one
                for c in list(open_cues["hud"]):
                    if c["style"] == style or (style == "big" and c["style"] == "big"):
                        c["t1"] = at
                        open_cues["hud"].remove(c)
                if bi == 0 and style == "question" and at <= start:
                    at = -0.4  # the hook question is fully visible on the very first frame
                c = {"type": "hud", "text": params["text"], "style": style, "t0": at, "t1": None,
                     "_until_beat": bi + int(params.get("beats", 1))}
                cues.append(c)
                open_cues["hud"].append(c)
                sfx.append({"t": max(0.0, at), "name": {"question": "boing", "big": "pop_big",
                                              "equation": "ding"}.get(style, "swish")})
            elif verb == "glass_box":
                existing = [c for c in cues if c["type"] == "box" and c.get("t1") is None]
                op = float(params.get("opacity", 1.0))
                if existing:
                    existing[-1]["keys"].append([at, op])
                    sfx.append({"t": at, "name": "swish"})
                else:
                    c = {"type": "box", "size": params.get("size", grid), "color": params.get("color", "orange"),
                         "t0": at, "t1": None, "keys": [[at, op]]}
                    cues.append(c)
                    open_cues["box"].append(c)
                    sfx.append({"t": at + 0.35, "name": "thud"})
            elif verb == "blocks":
                cells = _cells(params, grid)
                step = dur / max(1, len(cells))
                for n, cell in enumerate(cells):
                    tc = at + n * step
                    color = params.get("color", LAYER_COLORS[cell[2] % len(LAYER_COLORS)])
                    c = {"type": "block", "id": block_id, "cell": cell, "grid": grid, "color": color,
                         "t0": tc, "t1": None}
                    block_id += 1
                    cues.append(c)
                    open_cues["blocks"].append(c)
                    # throttle pops so fast fills don't turn into noise
                    if not sfx or sfx[-1]["name"] != "pop" or tc - sfx[-1]["t"] > 0.07:
                        sfx.append({"t": tc + 0.18, "name": "pop", "pitch": n % 10})
            elif verb == "edge":
                axis = params["axis"]
                for c in list(open_cues["edges"]):
                    if c["axis"] == axis:
                        c["t1"] = at
                        open_cues["edges"].remove(c)
                c = {"type": "edge", "axis": axis, "label": str(params.get("label", "")), "grid": grid,
                     "color": params.get("color", DIM_COLORS[axis]), "t0": at, "t1": None}
                cues.append(c)
                open_cues["edges"].append(c)
                sfx.append({"t": at, "name": "whoosh"})
            elif verb == "flash":
                cues.append({"type": "flash", "z": int(params.get("z", 0)), "t0": at})
                sfx.append({"t": at, "name": "chime"})
            elif verb == "camera":
                cues.append({"type": "camera", "preset": params.get("preset", "wide"), "t0": at,
                             "dur": float(params.get("move", 1.4))})
                if params.get("preset") not in ("orbit",) and bi > 0:
                    sfx.append({"t": at, "name": "whoosh"})
            elif verb == "confetti":
                cues.append({"type": "confetti", "t0": at, "seed": bi})
                sfx.append({"t": at, "name": "sparkle"})
                sfx.append({"t": at, "name": "tada"})
            elif verb == "sfx":
                sfx.append({"t": at, "name": params["name"], "pitch": int(params.get("pitch", 0))})
            elif verb == "clear":
                for what in params.get("what", ["hud"]):
                    if what == "objects":
                        for c in objects.values():
                            c["t1"] = at
                        objects.clear()
                    else:
                        close(what, at)
            elif verb in visuals.VERBS:
                try:
                    visuals.expand(verb, params, at, dur, cues, sfx, objects, bi)
                except visuals.VisualError as e:
                    raise LessonError(str(e)) from e
            elif verb == "follow_me":
                close("hud", at)
                cues.append({"type": "follow", "t0": at, "text": params.get("text", "FOLLOW ME!"),
                             "sub": params.get("sub", "for more fun math!")})
                sfx.extend([{"t": at, "name": "boing"}, {"t": at + 1.55, "name": "click"},
                            {"t": at + 1.6, "name": "ding"}, {"t": at + 1.65, "name": "sparkle"}])
            else:
                raise LessonError(f"beat {bi}: unknown action '{verb}'")
        t = end

    duration = t + TAIL
    for c in cues:
        c.pop("_until_beat", None)
        if "t1" in c and c["t1"] is None:
            c["t1"] = duration + 1
    sfx.sort(key=lambda e: e["t"])
    return {
        "id": lesson["id"],
        "fps": fps, "width": width, "height": height,
        "duration": round(duration, 3),
        "world": scene.get("world", "meadow"),
        "grid": grid,
        "frame": scene.get("frame"),
        "cues": deepcopy(cues),
        "sfx": sfx,
        "voice": voice,
        "beats": beat_times,
    }


def stand_up(timeline: dict) -> dict:
    """Turn a one-layer (flat) lesson into an upright wall facing the camera: y becomes height.

    Low, sky-showing cameras (the space theme) see a flat grid almost edge-on; standing it up keeps
    the sky in frame and shows the rows head-on. Lessons keep writing x/y as usual."""
    gx, gy, gz = timeline["grid"]
    if gz != 1:
        return timeline
    new_grid = [gx, 1, gy]
    timeline["grid"] = new_grid
    for c in timeline["cues"]:
        if "grid" in c:
            c["grid"] = new_grid
        if c["type"] == "block":
            x, y, _ = c["cell"]
            c["cell"] = [x, 0, y]
        elif c["type"] == "edge" and c["axis"] in ("y", "z"):
            c["axis"] = {"y": "z", "z": "y"}[c["axis"]]
        elif c["type"] == "box":
            sx, sy, sz = c["size"]
            c["size"] = [sx, sz, sy]
        elif c["type"] == "flash":
            c["all"] = True   # a flat lesson's only layer is now the whole wall
    timeline["upright"] = True
    return timeline
