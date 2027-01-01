"""funmathics: render narrated 3D math YouTube Shorts locally.

  uv run funmathics render lessons/volume-of-a-cube.yaml
  uv run funmathics render lessons/volume-of-a-cube.yaml --preview   # fast, low-res
  uv run funmathics batch lessons/                                   # render everything not yet rendered
  uv run funmathics stills lessons/volume-of-a-cube.yaml 1.5 8 20    # PNG frames at given seconds
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import yaml

from .choreo import build_timeline, stand_up
from .themes import THEMES, resolve

from .config import ROOT, settings
BLENDER_SCRIPT = ROOT / "blender" / "render_lesson.py"


def find_blender() -> str:
    for cand in (os.environ.get("BLENDER"), shutil.which("blender"),
                 "/Applications/Blender.app/Contents/MacOS/Blender"):
        if cand and Path(cand).exists():
            return cand
    sys.exit("Blender not found. Install it (brew install --cask blender) or set BLENDER=/path/to/blender")


def load_lesson(path: Path) -> dict:
    lesson = yaml.safe_load(path.read_text())
    lesson.setdefault("id", path.stem)
    return lesson


def output_name(lesson: dict, theme: str | None) -> str:
    main = lesson.get("theme", "meadow")
    return lesson["id"] if not theme or theme == main else f"{lesson['id']}-{theme}"


def prepare(lesson_path: Path, work: Path, preview: bool, theme_name: str | None = None) -> tuple[dict, Path]:
    """TTS + timeline + audio mix. Returns (timeline, timeline_json_path)."""
    from . import mix, tts

    lesson = load_lesson(lesson_path)
    tname, theme = resolve(lesson, theme_name)
    engine = lesson.get("tts")
    voice = theme["voice"]
    speed = float(theme["speed"])
    print(f"[{lesson['id']}] narration ({tts.engine_for(voice, engine)}/{voice})...")
    spoken = tts.speak_many([b["say"] for b in lesson["beats"]], engine=engine, voice=voice, speed=speed)
    narration = [a for a, _ in spoken]
    durations = [len(a) / 44100 for a in narration]

    w, h = (540, 960) if preview else (1080, 1920)
    timeline = build_timeline(lesson, durations, fps=30, width=w, height=h, words=[w for _, w in spoken])
    timeline["preview"] = preview
    timeline["theme"] = theme
    if theme.get("upright_flat") and lesson.get("scene", {}).get("upright", True):
        stand_up(timeline)
    work.mkdir(parents=True, exist_ok=True)
    tl_path = work / "timeline.json"
    tl_path.write_text(json.dumps(timeline, indent=1))

    print(f"[{lesson['id']}] mixing audio ({timeline['duration']:.1f}s)...")
    mix.mix(timeline, narration, theme["music"], work / "audio.wav", theme)
    meta = {k: lesson.get(k) for k in ("id", "title", "description", "tags")}
    eng = tts.engine_for(voice, engine)
    meta.update(audience=lesson.get("audience", "kids"), theme=tname, duration=timeline["duration"],
                setting=theme.get("setting"), engine=eng, voice=voice, speed=speed,
                temperature={"qwen": tts.QWEN_TEMPERATURE, "pocket": tts.POCKET_TEMPERATURE}.get(eng))
    (work / "meta.json").write_text(json.dumps(meta, indent=1))
    return timeline, tl_path


def run_blender(tl_path: Path, frames_dir: Path, extra: list[str] | None = None) -> None:
    cmd = [find_blender(), "-b", "--factory-startup", "-noaudio", "--python-exit-code", "1",
           "-P", str(BLENDER_SCRIPT), "--", "--timeline", str(tl_path), "--out", str(frames_dir)]
    cmd += extra or []
    subprocess.run(cmd, check=True)


def render(lesson_path: Path, out_dir: Path, preview: bool = False, keep_frames: bool = False,
           theme: str | None = None) -> Path:
    t0 = time.time()
    lesson_id = output_name(load_lesson(lesson_path), theme)
    work = out_dir / ".work" / (lesson_id + ("-preview" if preview else ""))
    timeline, tl_path = prepare(lesson_path, work, preview, theme)
    frames = work / "frames"
    print(f"[{lesson_id}] rendering 3D frames with Blender...")
    run_blender(tl_path, frames)

    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{lesson_id}{'-preview' if preview else ''}.mp4"
    print(f"[{lesson_id}] encoding {out}...")
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-y",
        "-framerate", str(timeline["fps"]), "-i", str(frames / "%05d.png"),
        "-i", str(work / "audio.wav"),
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-profile:v", "high", "-movflags", "+faststart",
        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-shortest", str(out),
    ], check=True)
    shutil.copy(work / "meta.json", out.with_suffix(".json"))
    if not preview:
        from . import docgen
        doc = docgen.write(lesson_path, json.loads((work / "meta.json").read_text()), timeline, timeline["theme"], out)
        print(f"[{lesson_id}] documented in {doc.relative_to(ROOT)}")
    if (settings().get("notify") or {}).get("whatsapp", {}).get("on_render", True):
        from .notify import send_video
        meta = json.loads((work / "meta.json").read_text())
        if send_video(out, f"🎬 New FunMathics video ready: {meta['title']} ({timeline['theme']['name']} theme)"):
            print(f"[{lesson_id}] sent to WhatsApp")
    if not keep_frames:
        shutil.rmtree(frames, ignore_errors=True)
    print(f"[{lesson_id}] done in {time.time() - t0:.0f}s -> {out}")
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="funmathics")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render", help="render one lesson")
    r.add_argument("lesson", type=Path)
    r.add_argument("--out", type=Path, default=ROOT / "out")
    r.add_argument("--preview", action="store_true", help="half resolution, fewer samples")
    r.add_argument("--keep-frames", action="store_true")
    r.add_argument("--theme", choices=list(THEMES), help="render in another theme (default: the lesson's)")
    b = sub.add_parser("batch", help="render every lesson in a folder that has no output yet")
    b.add_argument("folder", type=Path)
    b.add_argument("--out", type=Path, default=ROOT / "out")
    b.add_argument("--force", action="store_true", help="re-render even if the mp4 exists")
    b.add_argument("--themes", default="", help="comma-separated extra themes to render each lesson in")
    s = sub.add_parser("stills", help="render PNG stills at given times (seconds), for checking a lesson")
    s.add_argument("lesson", type=Path)
    s.add_argument("times", type=float, nargs="*", help="seconds; default: middle of every beat + the follow tap")
    s.add_argument("--out", type=Path, default=ROOT / "out")
    s.add_argument("--theme", choices=list(THEMES))
    a = sub.add_parser("audio", help="only build narration + music + sfx mix (no video)")
    a.add_argument("lesson", type=Path)
    a.add_argument("--out", type=Path, default=ROOT / "out")
    a.add_argument("--theme", choices=list(THEMES))
    w = sub.add_parser("write", help="write lessons with Claude from topics.yaml")
    w.add_argument("--limit", type=int, default=5)
    w.add_argument("--topics", type=Path, default=None)
    ex = sub.add_parser("explain", help="render 2D explainers (explainers/<id>.yaml + <id>.py)")
    ex.add_argument("scripts", type=Path, nargs="+")
    ex.add_argument("--out", type=Path, default=ROOT / "out")
    ex.add_argument("--preview", action="store_true", help="540x960 at 15 fps, no doc or WhatsApp")
    ex.add_argument("--no-send", action="store_true", help="do not send to WhatsApp")
    ex.add_argument("--voice", action="append", default=None, metavar="VOICE[=LABEL]",
                    help="render a variant with this narrator (repeatable), e.g. --voice pocket:anna='voice 4'; "
                         "writes out/<id>--<voice>.mp4 and leaves the main video alone")
    bt = sub.add_parser("explain-batch", help="render many explainers in parallel (default: every ready, unrendered one)")
    bt.add_argument("scripts", type=Path, nargs="*")
    bt.add_argument("--out", type=Path, default=ROOT / "out")
    bt.add_argument("--jobs", type=int, default=12, help="videos rendered at once")
    bt.add_argument("--tts-jobs", type=int, default=3, help="narration workers at once")
    bt.add_argument("--force", action="store_true", help="re-render videos that already exist")
    bt.add_argument("--send-each", action="store_true", help="send every video to WhatsApp, not one digest")
    bt.add_argument("--watch", type=float, default=0, metavar="MINUTES",
                    help="keep rendering scripts as they become ready; stop after this many idle minutes "
                         "(or when out/.batch-stop exists)")
    cv = sub.add_parser("covers", help="make the cover frame (out/<id>-cover.jpg) for explainers")
    cv.add_argument("scripts", type=Path, nargs="*", help="default: every rendered explainer without a cover")
    cv.add_argument("--out", type=Path, default=ROOT / "out")
    cv.add_argument("--jobs", type=int, default=10)
    cv.add_argument("--force", action="store_true", help="remake covers that exist")
    us = sub.add_parser("upload-short", help="upload one Short to the configured YouTube channel (dry run unless --upload)")
    us.add_argument("video", nargs="?", help="id (black-body-radiation-2d) or path to out/<id>.mp4")
    us.add_argument("--next", action="store_true", help="the oldest rendered explainer not yet on YouTube")
    us.add_argument("--upload", action="store_true", help="really upload (otherwise only show what would be sent)")
    us.add_argument("--privacy", choices=["private", "unlisted", "public"], help="override publish.youtube.privacy")
    us.add_argument("--existing", metavar="YOUTUBE_ID", help="the video is already on the channel: record it, upload nothing")
    us.add_argument("--set-thumbnail", action="store_true", help="already posted: set its cover as the thumbnail (no re-upload)")
    us.add_argument("--make-public", action="store_true", help="already posted: change its privacy to public")
    ua = sub.add_parser("upload-all", help="upload every unpublished Short one by one, with status (dry run unless --upload)")
    ua.add_argument("--platform", choices=["youtube", "tiktok", "instagram"], default="youtube",
                    help="where to upload (one platform per run; default youtube)")
    ua.add_argument("--upload", action="store_true", help="really upload (otherwise only list the queue)")
    ua.add_argument("--limit", type=int, help="upload at most this many")
    ua.add_argument("--privacy", choices=["private", "unlisted", "public"], help="override publish.youtube.privacy")
    ua.add_argument("--pause", type=float, default=5, help="seconds between uploads (default 5)")
    ua.add_argument("--every", type=float, metavar="HOURS",
                    help="with --upload: keep running, retrying every HOURS until nothing is left (e.g. 4)")
    dc = sub.add_parser("doc", help="rewrite docs/videos/<id>.md for rendered lessons")
    dc.add_argument("lessons", type=Path, nargs="+")
    dc.add_argument("--out", type=Path, default=ROOT / "out")
    c = sub.add_parser("check", help="validate lesson YAMLs")
    c.add_argument("lessons", type=Path, nargs="+")
    au = sub.add_parser("auth", help="connect a platform account (one-time)")
    au.add_argument("platform", choices=["youtube", "instagram", "tiktok"])
    au.add_argument("--check", action="store_true", help="youtube: show requested vs granted scopes (no sign-in, no tokens shown)")
    pb = sub.add_parser("publish", help="post rendered videos that haven't been posted yet")
    pb.add_argument("--limit", type=int, default=None, help="videos to post (default: publish.per_run)")
    pb.add_argument("--platforms", default="", help="comma-separated subset, e.g. youtube,tiktok")
    pb.add_argument("--dry-run", action="store_true")
    sub.add_parser("status", help="show what was posted where")
    sub.add_parser("review", help="list rendered videos and their review verdicts")
    apv = sub.add_parser("approve", help="approve videos for publishing")
    apv.add_argument("names", nargs="*")
    apv.add_argument("--all", action="store_true", help="approve every video not reviewed yet")
    rej = sub.add_parser("reject", help="keep videos from being published")
    rej.add_argument("names", nargs="+")
    rej.add_argument("--note", default="")
    sub.add_parser("auto", help="one unattended run: write -> render -> publish")
    isch = sub.add_parser("install-schedule", help="run `auto` daily via launchd (macOS)")
    isch.add_argument("--dry-run", action="store_true", help="print the plist instead of installing")
    args = ap.parse_args(argv)

    if args.cmd == "render":
        render(args.lesson, args.out, args.preview, args.keep_frames, args.theme)
    elif args.cmd == "batch":
        lessons = sorted(args.folder.glob("*.yaml"))
        extra = [t for t in args.themes.split(",") if t]
        jobs = [(lp, None) for lp in lessons] + [(lp, t) for lp in lessons for t in extra]
        failed = []
        for i, (lp, theme) in enumerate(jobs, 1):
            lid = output_name(load_lesson(lp), theme)
            if (args.out / f"{lid}.mp4").exists() and not args.force:
                print(f"[{i}/{len(jobs)}] skip {lid} (exists)")
                continue
            print(f"[{i}/{len(jobs)}] {lid}")
            try:
                render(lp, args.out, theme=theme)
            except Exception as e:  # keep going on a bad lesson
                print(f"!! {lid} failed: {e}")
                failed.append(lid)
        if failed:
            sys.exit(f"{len(failed)} lesson(s) failed: {', '.join(failed)}")
    elif args.cmd == "stills":
        lid = output_name(load_lesson(args.lesson), args.theme)
        work = args.out / ".work" / f"{lid}-stills"
        timeline, tl_path = prepare(args.lesson, work, preview=False, theme_name=args.theme)
        times = args.times or [round((a + b) / 2, 2) for a, b in timeline["beats"]] + [
            round(c["t0"] + 2.2, 2) for c in timeline["cues"] if c["type"] == "follow"]
        run_blender(tl_path, args.out / "stills" / lid, ["--times", *map(str, times)])
        print(f"stills in {args.out / 'stills' / lid}")
    elif args.cmd == "write":
        from .writer import write
        done = write(args.limit, args.topics)
        print(f"wrote {len(done)} lesson(s)")
    elif args.cmd == "explain":
        from . import explain
        bad = []
        for sp in args.scripts:
            try:
                if args.voice:
                    for v in args.voice:
                        voice, _, label = v.partition("=")
                        explain.render(sp, args.out, preview=args.preview, send=not args.no_send,
                                       voice=voice, label=label or None)
                else:
                    explain.render(sp, args.out, preview=args.preview, send=not args.no_send)
            except (subprocess.CalledProcessError, SystemExit) as e:
                print(f"FAILED {sp}: {e}")
                bad.append(sp)
        sys.exit(1 if bad else 0)
    elif args.cmd == "explain-batch":
        from . import batch
        if args.watch:
            sys.exit(batch.watch(args.out, args.jobs, args.tts_jobs, args.watch, args.send_each))
        sys.exit(batch.run(args.scripts or None, args.out, args.jobs, args.tts_jobs, args.force, args.send_each))
    elif args.cmd == "covers":
        from concurrent.futures import ThreadPoolExecutor
        from . import explain
        paths = args.scripts or [p for p in sorted(explain.EXPLAINERS.glob("*.yaml"))
                                 if (args.out / f"{p.stem}.mp4").exists()]
        paths = [p for p in paths if args.force or not (args.out / f"{Path(p).stem}-cover.jpg").exists()]
        print(f"{len(paths)} covers to make")

        def one(p):
            try:
                return p, explain.cover(p, args.out), None
            except Exception as e:
                return p, None, e
        bad = 0
        with ThreadPoolExecutor(args.jobs) as ex:
            for p, out, err in ex.map(one, paths):
                print(f"  {'ok  ' if out else 'FAIL'} {Path(p).stem}{'' if out else f': {err}'}", flush=True)
                bad += out is None
        sys.exit(1 if bad else 0)
    elif args.cmd == "upload-short":
        from .publish import short
        if args.set_thumbnail or args.make_public:
            if not args.video:
                raise SystemExit("--set-thumbnail/--make-public need the video id")
            sys.exit(short.update(args.video, args.set_thumbnail, args.make_public))
        if not args.video and not args.next:
            raise SystemExit("give a video id or --next")
        if args.existing and not args.video:
            raise SystemExit("--existing needs the video id it belongs to")
        sys.exit(short.run(None if args.next else args.video, args.upload, args.privacy, args.existing))
    elif args.cmd == "upload-all":
        from .publish import upload_all
        if args.every and args.upload:
            sys.exit(upload_all.loop(args.every, True, args.limit, args.privacy, args.pause, platform=args.platform))
        sys.exit(upload_all.run(args.upload, args.limit, args.privacy, args.pause, platform=args.platform))
    elif args.cmd == "doc":
        from . import docgen
        for lp in args.lessons:
            lid = load_lesson(lp)["id"]
            work = args.out / ".work" / lid
            if not (work / "timeline.json").exists():
                print(f"skip {lp}: render it first (no {work}/timeline.json)")
                continue
            tl = json.loads((work / "timeline.json").read_text())
            print(docgen.write(lp, json.loads((work / "meta.json").read_text()), tl, tl["theme"]))
    elif args.cmd == "check":
        from .writer import validate
        bad = 0
        for lp in args.lessons:
            errs = validate(load_lesson(lp))
            bad += bool(errs)
            print(f"{'OK ' if not errs else 'BAD'} {lp}" + "".join(f"\n    - {e}" for e in errs))
        sys.exit(1 if bad else 0)
    elif args.cmd == "auth":
        from .publish import instagram, tiktok, youtube
        if args.check:
            if args.platform != "youtube":
                raise SystemExit("--check is only for youtube")
            sys.exit(1 if youtube.check_scopes() else 0)
        {"youtube": youtube, "instagram": instagram, "tiktok": tiktok}[args.platform].auth()
    elif args.cmd == "publish":
        from .publish.run import publish
        plats = [p for p in args.platforms.split(",") if p] or None
        sys.exit(1 if publish(args.limit, plats, args.dry_run) else 0)
    elif args.cmd == "status":
        from .publish.run import status
        status()
    elif args.cmd == "review":
        from .publish.run import review_list
        review_list()
    elif args.cmd in ("approve", "reject"):
        from .publish.run import set_verdict
        set_verdict(args.names, "approved" if args.cmd == "approve" else "rejected",
                    getattr(args, "note", ""), getattr(args, "all", False))
    elif args.cmd == "auto":
        from .auto import run
        run()
    elif args.cmd == "install-schedule":
        from .auto import install_schedule
        install_schedule(args.dry_run)
    elif args.cmd == "audio":
        lid = output_name(load_lesson(args.lesson), args.theme)
        work = args.out / ".work" / lid
        prepare(args.lesson, work, preview=False, theme_name=args.theme)
        print(f"audio: {work / 'audio.wav'}")


if __name__ == "__main__":
    main()
