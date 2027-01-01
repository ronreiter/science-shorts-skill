"""Mix narration, background music (ducked under the voice) and sound effects."""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.ndimage import maximum_filter1d, uniform_filter1d

from . import synth
from .synth import SR, place

ASSETS = Path(__file__).resolve().parent.parent / "assets"

MUSIC_LEVEL = 0.38   # music under narration (before ducking)
DUCK = 0.50          # how far music dips while someone is talking (0..1)
SFX_LEVEL = 0.55


def _load_custom_music(duration: float, seed: int) -> np.ndarray | None:
    """If you drop royalty-free tracks in assets/music/, one is picked per lesson."""
    folder = ASSETS / "music"
    tracks = sorted(p for p in folder.glob("*") if p.suffix.lower() in {".mp3", ".wav", ".m4a", ".flac", ".ogg"})
    if not tracks:
        return None
    track = tracks[seed % len(tracks)]
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-stream_loop", "-1", "-i", str(track),
                          "-t", f"{duration:.3f}", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                         check=True, capture_output=True).stdout
    music = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).astype(np.float64)
    fade = int(1.5 * SR)
    music[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return music / (np.max(np.abs(music)) + 1e-9) * 0.9


def mix(timeline: dict, narration: list[np.ndarray], music_cfg: dict, out_wav: Path,
        theme: dict | None = None) -> None:
    theme = theme or {}
    duration = timeline["duration"]
    n = int(duration * SR)

    voice = np.zeros((n, 2))
    for v, audio in zip(timeline["voice"], narration):
        place(voice, audio, v["t"], 1.0)

    seed = int(music_cfg.get("seed", 0))
    music = _load_custom_music(duration, seed)
    if music is None:
        music = synth.make_music(duration, bpm=float(music_cfg.get("bpm", 104)), seed=seed,
                                 transpose=int(music_cfg.get("transpose", 0)),
                                 style=music_cfg.get("style", "happy"))
    music = np.pad(music, ((0, max(0, n - len(music))), (0, 0)))[:n]

    # side-chain style ducking driven by the narration envelope
    env = np.abs(voice[:, 0])
    env = maximum_filter1d(env, size=int(0.05 * SR))
    env = uniform_filter1d(env, size=int(0.25 * SR))
    env = np.clip(env / (np.percentile(env[env > 1e-4], 90) + 1e-9) if np.any(env > 1e-4) else env, 0, 1)
    gain = 1.0 - DUCK * env
    music *= (MUSIC_LEVEL * gain)[:, None]

    fx = np.zeros((n, 2))
    sfx_map = theme.get("sfx_map", {})
    level = SFX_LEVEL * float(theme.get("sfx_level", 1.0))
    for i, e in enumerate(timeline["sfx"]):
        name = sfx_map.get(e["name"], e["name"])
        snd = synth.sfx(name, pitch=e.get("pitch", 0), seed=i)
        pan = 0.0 if name not in ("pop", "blip") else ((i % 5) - 2) * 0.12
        place(fx, snd, e["t"], synth.SFX_GAIN.get(name, 0.5) * level, pan)

    out = voice + music + fx
    # gentle fade in/out and a soft limiter
    fi = int(0.03 * SR)
    out[:fi] *= np.linspace(0, 1, fi)[:, None]
    out = np.tanh(out * 1.1) / np.tanh(1.1)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(out_wav, out.astype(np.float32), SR)
