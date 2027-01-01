"""Render many 2D explainers in parallel.

  uv run funmathics explain-batch [scripts...] [--jobs 12] [--tts-jobs 3] [--force] [--send-each]

With no scripts: every explainers/*.yaml that is ready (no `ready: false`) and not yet rendered
(no out/<id>.mp4). Steps:
  1. narration: every missing line of every script, in a few parallel TTS workers (the voice model loads
     once per worker, not once per video); a script whose narration fails is dropped, not the batch
  2. video: up to --jobs renders at once, each its own process, logging to out/.work/<id>.log
  3. a WhatsApp digest with the counts (each video is not sent separately unless --send-each)
Progress is kept in out/batch-status.json. Re-running picks up whatever is still missing.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .config import ROOT, video_is_current
from .explain import EXPLAINERS, check, load


def _posted() -> set[str]:
    """Videos already posted on every platform: a new render could not replace them anywhere."""
    try:
        from .publish import state
        from .publish.upload_all import PLATFORMS
        rows = state.all_rows(state.db())
        on = {p: {r[0] for r in rows if r[1] == p and r[2] == "posted"} for p in PLATFORMS}
        return set.intersection(*on.values())
    except Exception:
        return set()


def pending(scripts: list[Path] | None, out_dir: Path, force: bool) -> list[Path]:
    paths = [Path(p).resolve() for p in scripts] if scripts else sorted(EXPLAINERS.glob("*.yaml"))
    todo = []
    posted = _posted()
    for p in paths:
        try:  # a script being written right now may be half-saved or have no scene file yet: skip it this pass
            spec = load(p)
            p.with_suffix(".py").stat()
        except Exception:
            continue
        if spec.get("ready") is False:
            continue
        if check(spec, p):
            print(f"[batch] skip {p.name}: {'; '.join(check(spec, p))}")
            continue
        if not force and video_is_current(spec["id"], out_dir):
            continue        # rendered after its script, scene and the kit were last changed
        if not force and spec["id"] in posted:
            continue        # already posted everywhere: a new render could not replace it
        todo.append(p)
    return todo


def narrate(paths: list[Path], tts_jobs: int) -> list[Path]:
    """Synthesize every missing line up front. Returns the scripts whose narration is complete."""
    from . import tts
    groups: dict[tuple, list[Path]] = {}
    for p in paths:
        s = load(p)
        groups.setdefault((s["voice"], float(s["speed"])), []).append(p)
    ok = []
    for (voice, speed), ps in groups.items():
        chunks = [ps[i::tts_jobs] for i in range(min(tts_jobs, len(ps)))]

        def run(chunk):
            lines = [b["say"] for p in chunk for b in load(p)["beats"]]
            try:
                tts.speak_many(lines, voice=voice, speed=speed)
                return chunk, []
            except Exception as e:  # one bad line fails the whole worker run: retry each script alone
                print(f"[batch] narration chunk failed ({type(e).__name__}); retrying script by script")
                good, bad = [], []
                for p in chunk:
                    try:
                        tts.speak_many([b["say"] for b in load(p)["beats"]], voice=voice, speed=speed)
                        good.append(p)
                    except Exception as e2:
                        print(f"[batch] narration failed for {p.stem}: {e2}")
                        bad.append(p)
                return good, bad

        with ThreadPoolExecutor(len(chunks)) as ex:
            for good, _bad in ex.map(run, chunks):
                ok += good
    return ok


def render_one(p: Path, out_dir: Path, send: bool) -> tuple[Path, bool, float]:
    t = time.time()
    log = out_dir / ".work" / f"{p.stem}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "funmathics", "explain", str(p), "--out", str(out_dir)]
    if not send:
        cmd.append("--no-send")
    with open(log, "w") as f:
        r = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, cwd=ROOT,
                           env={**os.environ, "PYTHONUNBUFFERED": "1"})
    return p, r.returncode == 0 and (out_dir / f"{p.stem}.mp4").exists(), time.time() - t


def run(scripts=None, out_dir: Path = ROOT / "out", jobs: int = 12, tts_jobs: int = 3, force=False,
        send_each=False, digest=True) -> int:
    t0 = time.time()
    status_path = out_dir / "batch-status.json"
    todo = pending(scripts, out_dir, force)
    print(f"[batch] {len(todo)} to render with {jobs} at a time")
    if not todo:
        return 0
    status = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "total": len(todo), "done": [], "failed": []}

    def save():
        status["elapsed_s"] = round(time.time() - t0)
        status_path.write_text(json.dumps(status, indent=1))

    print("[batch] narration...")
    ready = narrate(todo, tts_jobs)
    status["failed"] += [{"id": p.stem, "step": "narration"} for p in todo if p not in ready]
    print(f"[batch] narration done for {len(ready)}/{len(todo)} in {time.time() - t0:.0f}s")
    save()

    with ThreadPoolExecutor(jobs) as ex:
        futs = [ex.submit(render_one, p, out_dir, send_each) for p in ready]
        for n, f in enumerate(as_completed(futs), 1):
            p, ok, dt = f.result()
            (status["done"] if ok else status["failed"]).append(
                {"id": p.stem, "seconds": round(dt)} if ok else {"id": p.stem, "step": "render", "log": f".work/{p.stem}.log"})
            print(f"[batch] {n}/{len(ready)} {'ok  ' if ok else 'FAIL'} {p.stem} ({dt:.0f}s)", flush=True)
            save()

    mins = (time.time() - t0) / 60
    msg = f"🎬 FunMathics batch: {len(status['done'])} new explainers rendered in {mins:.0f} min"
    if status["failed"]:
        msg += f", {len(status['failed'])} failed ({', '.join(x['id'] for x in status['failed'][:8])})"
    print(f"[batch] {msg}")
    if digest and not send_each:
        try:
            from .notify import send_text
            send_text(msg)
        except Exception as e:  # pragma: no cover
            print(f"[batch] digest not sent: {e}")
    return 1 if status["failed"] else 0



def watch(out_dir: Path = ROOT / "out", jobs: int = 12, tts_jobs: int = 3, idle_minutes: float = 60,
          send_each: bool = False) -> int:
    """Keep `jobs` renders running: start a ready script as soon as a slot frees up. Stops after
    idle_minutes with nothing to do (or when out/.batch-stop exists). Renders do not send; WhatsApp
    delivery runs separately (tools/send_missing.py --loop), so a slow send never stalls rendering."""
    from concurrent.futures import FIRST_COMPLETED, wait
    stop = out_dir / ".batch-stop"
    stop.unlink(missing_ok=True)
    t0, idle_since = time.time(), time.time()
    running, done, failed = {}, [], set()
    with ThreadPoolExecutor(jobs) as ex:
        while True:
            if not stop.exists():
                busy = {p.stem for p in running.values()}
                for p in pending(None, out_dir, False):
                    if len(running) >= jobs:
                        break
                    if p.stem not in busy and p.stem not in failed:
                        running[ex.submit(render_one, p, out_dir, send_each)] = p
                        print(f"[batch] start {p.stem}", flush=True)
            if not running:
                if stop.exists() or time.time() - idle_since > idle_minutes * 60:
                    break
                time.sleep(30)
                continue
            fin, _ = wait(list(running), timeout=30, return_when=FIRST_COMPLETED)
            for f in fin:
                p, ok, dt = f.result()
                del running[f]
                (done.append if ok else lambda x: failed.add(x))(p.stem)
                print(f"[batch] {'ok  ' if ok else 'FAIL'} {p.stem} ({dt:.0f}s) [{len(done)} done]", flush=True)
                idle_since = time.time()
    msg = f"🎬 FunMathics: {len(done)} new explainers rendered in {(time.time() - t0) / 3600:.1f} h"
    if failed:
        msg += f"; {len(failed)} failed: {', '.join(sorted(failed)[:10])}"
    print(f"[batch] {msg}")
    return 1 if failed else 0
