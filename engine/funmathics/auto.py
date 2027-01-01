"""One unattended pipeline run: write -> render -> publish. Scheduled by launchd (install-schedule)."""
from __future__ import annotations

import fcntl
import os
import plistlib
import shutil
import subprocess
import time
from pathlib import Path

import yaml

from .config import LESSONS, OUT, ROOT, STATE_DIR, settings


def _lesson_order() -> list[Path]:
    """topics.yaml order first, then any other lessons alphabetically."""
    from .writer import load_topics

    order = [LESSONS / f"{t['id']}.yaml" for t in load_topics()]
    order = [p for p in order if p.exists()]
    rest = sorted(p for p in LESSONS.glob("*.yaml") if p not in order)
    return order + rest


def _out_name(lesson_path: Path, theme: str | None) -> str:
    from .cli import output_name

    lesson = yaml.safe_load(lesson_path.read_text())
    lesson.setdefault("id", lesson_path.stem)
    return output_name(lesson, theme)


def run() -> None:
    from .cli import render
    from .publish.run import publish, queue
    from .writer import pending_topics, write

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    lock = open(STATE_DIR / "auto.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("[auto] another run is in progress; exiting")
        return
    cfg = settings()["auto"]
    platforms = settings()["publish"]["platforms"]
    t0 = time.time()
    print(f"[auto] start {time.strftime('%Y-%m-%d %H:%M')}")

    # 1) keep a few lessons written ahead (Claude)
    jobs = [(lp, th) for lp in _lesson_order() for th in [None, *cfg.get("themes", [])]
            if not (OUT / f"{_out_name(lp, th)}.mp4").exists()]
    need = cfg.get("write_ahead", 5) - len({lp for lp, _ in jobs})
    if need > 0 and pending_topics():
        try:
            write(need)
        except Exception as e:  # missing credentials etc. - rendering/publishing still continue
            print(f"[auto] lesson writing skipped: {e}")
        jobs = [(lp, th) for lp in _lesson_order() for th in [None, *cfg.get("themes", [])]
                if not (OUT / f"{_out_name(lp, th)}.mp4").exists()]

    # 2) keep a few videos rendered ahead
    ready = len(queue(platforms))
    for lp, th in jobs:
        if ready >= cfg.get("render_ahead", 3):
            break
        try:
            render(lp, OUT, theme=th)
            ready += 1
        except Exception as e:
            print(f"[auto] render failed for {lp.name} ({th or 'main'}): {e}")

    # 3) publish
    failures = publish()
    print(f"[auto] done in {time.time() - t0:.0f}s ({failures} publish failure(s))")


LABEL = "com.funmathics.auto"


def install_schedule(dry_run: bool = False) -> Path:
    uv = shutil.which("uv") or str(Path.home() / ".local/bin/uv")
    times = settings()["auto"].get("schedule", ["09:00"])
    log = Path.home() / "Library/Logs/funmathics.log"
    plist = {
        "Label": LABEL,
        "ProgramArguments": [uv, "run", "--project", str(ROOT), "funmathics", "auto"],
        "WorkingDirectory": str(ROOT),
        "StartCalendarInterval": [{"Hour": int(t.split(":")[0]), "Minute": int(t.split(":")[1])} for t in times],
        "StandardOutPath": str(log), "StandardErrorPath": str(log),
        "EnvironmentVariables": {"PATH": f"{Path(uv).parent}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                                 "PYTHONUNBUFFERED": "1"},
        "ProcessType": "Background", "LowPriorityIO": False,
    }
    path = Path.home() / f"Library/LaunchAgents/{LABEL}.plist"
    if dry_run:
        print(plistlib.dumps(plist).decode())
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(plistlib.dumps(plist))
    uid = os.getuid()
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], capture_output=True)
    subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(path)], check=True)
    print(f"Installed {path}\nRuns daily at {', '.join(times)}; log: {log}")
    print("Tip: keep the Mac awake at those times, e.g.  sudo pmset repeat wakeorpoweron MTWRFSU 08:55:00")
    return path
