"""Paths and settings shared by the pipeline."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get("FUNMATHICS_OUT", ROOT / "out"))
LESSONS = ROOT / "lessons"
CONFIG_DIR = Path(os.environ.get("FUNMATHICS_CONFIG", Path.home() / ".config" / "funmathics"))
STATE_DIR = Path(os.environ.get("FUNMATHICS_STATE", Path.home() / ".local" / "share" / "funmathics"))


@lru_cache
def settings() -> dict:
    return yaml.safe_load((ROOT / "funmathics.yaml").read_text())


def secret_path(name: str) -> Path:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(CONFIG_DIR, 0o700)
    return CONFIG_DIR / name


def video_is_current(vid: str, out_dir: Path | None = None) -> bool:
    """True if out/<vid>.mp4 is newer than its script, its scene and the shared explainer kit (whose layout,
    e.g. the header, is in every frame). Missing scripts (old lessons) count as current."""
    out_dir = out_dir or OUT
    mp4 = out_dir / f"{vid}.mp4"
    if not mp4.exists():
        return False
    ex = ROOT / "explainers"
    srcs = [ex / f"{vid}.yaml", ex / f"{vid}.py"]
    if not srcs[0].exists():
        return True
    srcs.append(ex / "kit.py")
    return mp4.stat().st_mtime >= max(p.stat().st_mtime for p in srcs if p.exists())
