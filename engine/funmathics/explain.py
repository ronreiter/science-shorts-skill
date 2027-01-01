"""2D animated explainers: narration -> timing -> Manim animation -> mix -> mp4 -> record.

An explainer is two files in explainers/:
  <id>.yaml   the script: title, narrator, music, and beats (one spoken sentence each, optional sfx)
  <id>.py     the animation: a Manim scene `Video(Explainer)` built on explainers/kit.py, which waits for
              beats and words so every animation lands on the narration

Run: uv run funmathics explain explainers/<id>.yaml [--preview]
Manim runs in its own uv environment (it needs cairo/pango from Homebrew: brew install pkg-config cairo pango).
"""
from __future__ import annotations

import json
import re
import os
import shutil
import subprocess
import time
from pathlib import Path

import yaml

from .choreo import resolve_at
from .config import ROOT, settings

EXPLAINERS = ROOT / "explainers"
MANIM = ["uv", "run", "--no-project", "--python", "3.12", "--with", "manim==0.19.2", "manim"]
GAP = 0.55          # silence between sentences
LEAD_IN = 0.6       # before the first sentence
TAIL = 2.4          # after the last sentence (the follow card)
DEFAULTS = {"voice": "pocket:eve", "speed": 1.0, "music": {"style": "ambient", "bpm": 60, "seed": 1}}


def load(path: Path) -> dict:
    spec = yaml.safe_load(Path(path).read_text())
    spec.setdefault("id", Path(path).stem)
    for k, v in DEFAULTS.items():
        spec.setdefault(k, v)
    return spec


def check(spec: dict, path: Path) -> list[str]:
    errs = []
    for k in ("title", "description", "beats"):
        if not spec.get(k):
            errs.append(f"missing {k}")
    for i, b in enumerate(spec.get("beats", [])):
        if not str(b.get("say", "")).strip():
            errs.append(f"beat {i}: empty say")
    if not Path(path).with_suffix(".py").exists():
        errs.append(f"missing animation file {Path(path).with_suffix('.py').name}")
    return errs


def timing(spec: dict, spoken: list) -> dict:
    """Absolute start/end of every sentence and word, plus the sound effects."""
    t = LEAD_IN
    beats, sfx, voice = [], [], []
    for i, (beat, (audio, words)) in enumerate(zip(spec["beats"], spoken)):
        d = len(audio) / 44100
        absw = [[w, round(t + s, 3), round(t + e, 3)] for w, s, e in words]
        beats.append({"t0": round(t, 3), "t1": round(t + d, 3), "say": beat["say"], "words": absw})
        voice.append({"t": t})
        for fx in beat.get("sfx", []) or []:
            sfx.append({"t": t + resolve_at(fx.get("at", 0.0), words, i), "name": fx["name"]})
        t += d + GAP + float(beat.get("pause", 0))
    return {"title": spec["title"], "beats": beats, "voice": voice, "sfx": sfx,
            "duration": round(t - GAP + TAIL, 3)}


def cover(path: Path, out_dir: Path = ROOT / "out") -> Path:
    """The Short's cover frame (1080x1920 JPEG, out/<id>-cover.jpg): the scene's opening question laid out as
    a still (kit.Explainer in FM_COVER mode). Uses the cached narration, so it takes seconds."""
    import tempfile

    from . import tts
    path = Path(path).resolve()
    spec = load(path)
    out = out_dir / f"{spec['id']}-cover.jpg"
    spoken = tts.speak_many([b["say"] for b in spec["beats"]], voice=spec["voice"], speed=float(spec["speed"]))
    with tempfile.TemporaryDirectory() as d:
        tl = Path(d) / "timing.json"
        tl.write_text(json.dumps(timing(spec, spoken)))
        env = {**os.environ, "FM_TIMING": str(tl), "FM_COVER": "1", "PYTHONPATH": str(EXPLAINERS)}
        subprocess.run([*MANIM, "render", "-s", "--format", "png", "--disable_caching", "--progress_bar", "none",
                        "-r", "1080,1920", "--media_dir", f"{d}/media", "-o", "cover",
                        str(path.with_suffix(".py")), "Video"], check=True, env=env, cwd=EXPLAINERS,
                       capture_output=True)
        png = next(Path(d, "media").rglob("cover*.png"))
        out_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(png), "-q:v", "2", str(out)], check=True)
    return out


def render(path: Path, out_dir: Path = ROOT / "out", preview: bool = False, send: bool = True,
           voice: str | None = None, label: str | None = None) -> Path:
    """Render one explainer. voice: try a different narrator; the result is a variant,
    out/<id>--<voice>.mp4, with no publish metadata and no docs page (it is for listening, not posting)."""
    from . import docgen, mix, tts

    t_start = time.time()
    path = Path(path).resolve()
    spec = load(path)
    errs = check(spec, path)
    if errs:
        raise SystemExit(f"{path.name}: " + "; ".join(errs))
    vid = spec["id"]
    variant = None
    if voice:
        spec["voice"] = voice
        variant = re.sub(r"[^a-z0-9]+", "-", voice.lower()).strip("-")
        vid = f"{vid}--{variant}"
    work = out_dir / ".work" / (vid + ("-preview" if preview else ""))
    work.mkdir(parents=True, exist_ok=True)

    print(f"[{vid}] narration ({spec['voice']})...")
    spoken = tts.speak_many([b["say"] for b in spec["beats"]], voice=spec["voice"], speed=float(spec["speed"]))
    tl = timing(spec, spoken)
    tl_path = work / "timing.json"
    tl_path.write_text(json.dumps(tl, indent=1))

    print(f"[{vid}] mixing audio ({tl['duration']:.1f}s)...")
    mix.mix(tl, [a for a, _ in spoken], spec["music"], work / "audio.wav", {"sfx_level": 0.8})

    print(f"[{vid}] animating with Manim...")
    res = ["-r", "540,960", "--fps", "15"] if preview else ["-r", "1080,1920", "--fps", "30"]
    env = {**os.environ, "FM_TIMING": str(tl_path), "PYTHONPATH": str(EXPLAINERS)}
    subprocess.run([*MANIM, "render", "--disable_caching", "--progress_bar", "none", *res,
                    "--media_dir", str(work / "media"), "-o", "scene.mp4", str(path.with_suffix(".py")), "Video"],
                   check=True, env=env, cwd=EXPLAINERS)
    scene = next((work / "media").rglob("scene.mp4"))

    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{vid}{'-preview' if preview else ''}.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(scene), "-i", str(work / "audio.wav"),
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-profile:v", "high", "-movflags", "+faststart",
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                    "-shortest", str(out.with_name(out.stem + ".part.mp4"))], check=True)
    # swap in whole: an uploader reading out/<id>.mp4 must never see a half-written file
    os.replace(out.with_name(out.stem + ".part.mp4"), out)
    meta = {k: spec.get(k) for k in ("id", "title", "description", "tags")}
    meta.update(audience=spec.get("audience", "teens"), format="2d-explainer", duration=tl["duration"],
                voice=spec["voice"], engine=tts.engine_for(spec["voice"]), speed=spec["speed"])
    if variant:
        if send and not preview:
            from .notify import send_video
            if send_video(out, f"🎙️ {spec['title']} narrated by {label or voice}"):
                print(f"[{vid}] sent to WhatsApp")
        shutil.rmtree(work, ignore_errors=True)
        print(f"[{vid}] done in {time.time() - t_start:.0f}s -> {out}")
        return out
    out.with_suffix(".json").write_text(json.dumps(meta, indent=1))
    if not preview:
        try:
            print(f"[{vid}] cover -> {cover(path, out_dir).name}")
        except Exception as e:  # a cover problem must not lose the video
            print(f"[{vid}] cover FAILED: {e}")
        doc = docgen.write_explainer(path, spec, tl, meta)
        print(f"[{vid}] documented in {doc.relative_to(ROOT)}")
        if send and (settings().get("notify") or {}).get("whatsapp", {}).get("on_render", True):
            from .notify import send_video
            if send_video(out, f"🎬 New FunMathics explainer: {spec['title']}"):
                print(f"[{vid}] sent to WhatsApp")
                with open(out_dir / "whatsapp-sent.txt", "a") as f:    # ledger: tools/send_missing.py
                    f.write(vid + "\n")
            else:
                print(f"[{vid}] WhatsApp send FAILED")
        shutil.rmtree(work / "media", ignore_errors=True)
    print(f"[{vid}] done in {time.time() - t_start:.0f}s -> {out}")
    return out
