"""Local text-to-speech with caching.

Engines:
- qwen:   Qwen3-TTS CustomVoice (Apache-2.0), most natural; runs in its own uv env (qwen_worker.py),
          word timings from Whisper. Voice ids look like "qwen:aiden".
- pocket: Kyutai Pocket TTS, "pocket:eve" (pocket_worker.py).
- chatterbox: Chatterbox (Resemble AI, MIT), "chatterbox:default" or "chatterbox:default@0.35/0.4"
          (expressiveness / pacing), or a reference wav path after the colon (chatterbox_worker.py).
- kokoro: Kokoro-82M (Apache-2.0), fast, built-in word timestamps.
- say:    macOS `say` fallback (always available, robotic).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from .synth import SR

CACHE = Path(os.environ.get("FUNMATHICS_CACHE", Path.home() / ".cache" / "funmathics" / "tts"))
_pipeline = None


def _kokoro(text: str, voice: str, speed: float):
    global _pipeline
    if _pipeline is None:
        import warnings
        warnings.filterwarnings("ignore")
        from kokoro import KPipeline
        _pipeline = KPipeline(lang_code=voice[0], repo_id="hexgrad/Kokoro-82M")
    chunks, words, offset = [], [], 0.0
    for r in _pipeline(text, voice=voice, speed=speed):
        a = r.audio.numpy()
        for tok in r.tokens or []:
            if tok.start_ts is not None and re.search(r"\w", tok.text):
                words.append([tok.text, offset + tok.start_ts, offset + (tok.end_ts or tok.start_ts)])
        chunks.append(a)
        offset += len(a) / 24000
    audio = np.concatenate(chunks)
    return resample_poly(audio, 147, 80), words  # 24000 -> 44100


def _estimate_words(text: str, dur: float):
    """Rough word timings by character position (for engines without timestamps)."""
    toks = list(re.finditer(r"[\w']+", text))
    n = max(1, len(text))
    return [[m.group(), dur * m.start() / n, dur * m.end() / n] for m in toks]


def _say(text: str, voice: str, speed: float) -> np.ndarray:
    with tempfile.TemporaryDirectory() as d:
        aiff = Path(d) / "s.aiff"
        wav = Path(d) / "s.wav"
        subprocess.run(["say", "-v", voice, "-r", str(int(175 * speed)), "-o", str(aiff), text], check=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(aiff), "-ar", str(SR), "-ac", "1", str(wav)],
                       check=True)
        audio, _ = sf.read(wav)
    return audio


def _trim(audio: np.ndarray, thresh=0.01):
    idx = np.where(np.abs(audio) > thresh)[0]
    if len(idx) == 0:
        return audio, 0.0
    a = max(0, idx[0] - int(0.02 * SR))
    b = min(len(audio), idx[-1] + int(0.08 * SR))
    return audio[a:b], a / SR


def engine_for(voice: str, engine: str | None = None) -> str:
    if engine:
        return engine
    if voice.startswith("qwen:"):
        return "qwen"
    if voice.startswith("pocket:"):
        return "pocket"
    if voice.startswith("chatterbox:"):
        return "chatterbox"
    return "kokoro"


# Qwen sampling temperature. 0.3 keeps Aiden's pitch and pace even from line to line (about 3x
# steadier between sentences than the model's default 0.9, measured with pYIN over a test script).
QWEN_TEMPERATURE = 0.3


def _paths(text, engine, voice, speed):
    tag = {"qwen": f"|t{QWEN_TEMPERATURE}", "pocket": f"|t{POCKET_TEMPERATURE}"}.get(engine, "")
    key = hashlib.sha1(f"{engine}|{voice}|{speed}|{text}{tag}".encode()).hexdigest()[:16]
    return CACHE / f"{key}.wav", CACHE / f"{key}.words.json"


QWEN_CMD = ["uv", "run", "--no-project", "--python", "3.12", "--with", "qwen-tts==0.1.1",
            "--with", "setuptools<81", "python"]


POCKET_CMD = ["uv", "run", "--no-project", "--python", "3.12", "--with", "pocket-tts==4.0.1", "--with", "soundfile",
              "--with", "tokenizers<0.23", "--with", "transformers", "--with", "librosa", "python"]
POCKET_TEMPERATURE = 0.5

CHATTERBOX_CMD = ["uv", "run", "--no-project", "--python", "3.12", "--with", "chatterbox-tts==0.1.7",
                  "--with", "soundfile", "--with", "setuptools<81", "python"]


def _chatterbox_fields(name: str) -> dict:
    """"default@0.35/0.4" -> built-in voice, exaggeration 0.35, cfg 0.4."""
    voice, _, knobs = name.partition("@")
    ex, _, cfg = knobs.partition("/")
    return {"voice": voice or "default", "exaggeration": float(ex or 0.4), "cfg": float(cfg or 0.45)}

# Qwen delivery presets: "qwen:aiden@calm" = speaker aiden + this spoken-style instruction.
QWEN_STYLES = {
    "calm": ("Calm, even, matter-of-fact narration, like a science documentary. Relaxed, steady pitch and "
             "moderate pace. Neutral and understated: no excitement, no drama, no exaggerated emphasis. "
             "Pause briefly at commas and full stops."),
    "flat": ("Flat, neutral, unemotional reading voice. Keep the pitch level and the pace steady. "
             "No emphasis on individual words. Clear pauses at the end of each sentence."),
}


def _qwen_fields(name: str) -> dict:
    speaker, _, style = name.partition("@")
    return {"speaker": speaker, "temperature": QWEN_TEMPERATURE, "instruct": QWEN_STYLES.get(style, style) if style else ""}


# engine -> (command, worker script, spec fields)
WORKERS = {
    "qwen": (QWEN_CMD, "qwen_worker.py", lambda name: _qwen_fields(name)),
    "pocket": (POCKET_CMD, "pocket_worker.py",
               lambda name: {"voice": name, "temperature": POCKET_TEMPERATURE}),
    "chatterbox": (CHATTERBOX_CMD, "chatterbox_worker.py", _chatterbox_fields),
}


def _worker_batch(engine: str, texts: list[str], voice: str, speed: float) -> None:
    """Generate all missing lines in one worker run (the model loads once)."""
    cmd, script, fields = WORKERS[engine]
    name = voice.split(":", 1)[1]
    with tempfile.TemporaryDirectory() as d:
        jobs = [{"text": t, "wav": f"{d}/{i}.wav", "words": f"{d}/{i}.json"} for i, t in enumerate(texts)]
        spec = Path(d) / "jobs.json"
        spec.write_text(json.dumps({**fields(name), "jobs": jobs}))
        worker = Path(__file__).with_name(script)
        env = {**os.environ, "PYTORCH_ENABLE_MPS_FALLBACK": "1", "TOKENIZERS_PARALLELISM": "false"}
        cwd = worker.parent
        if engine == "chatterbox":
            # run outside the repo: uv otherwise layers the project .venv underneath, and its packages
            # (e.g. `kernels`) break transformers 5.2. PYTHONPATH keeps the shared helpers importable.
            env.pop("VIRTUAL_ENV", None)
            env["PYTHONPATH"] = str(worker.parent)
            cwd = d
        subprocess.run([*cmd, str(worker), str(spec)], check=True, env=env, cwd=cwd)
        for j in jobs:
            audio, sr = sf.read(j["wav"])
            g = np.gcd(SR, sr)
            audio = resample_poly(audio, SR // g, sr // g)
            if abs(speed - 1.0) > 0.01:  # gentle tempo change, keeps pitch
                audio = _tempo(audio, speed)
                words = [[w, a / speed, b / speed] for w, a, b in json.loads(Path(j["words"]).read_text())]
            else:
                words = json.loads(Path(j["words"]).read_text())
            _store(j["text"], engine, voice, speed, audio, words)


def _tempo(audio: np.ndarray, speed: float) -> np.ndarray:
    with tempfile.TemporaryDirectory() as d:
        sf.write(f"{d}/a.wav", audio, SR)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", f"{d}/a.wav", "-filter:a", f"atempo={speed}",
                        f"{d}/b.wav"], check=True)
        out, _ = sf.read(f"{d}/b.wav")
    return out


def _store(text, engine, voice, speed, audio, words):
    audio, cut = _trim(audio)
    if not words:
        words = _estimate_words(text, len(audio) / SR)
    else:
        words = [[w, max(0.0, a - cut), max(0.0, b - cut)] for w, a, b in words]
    audio = audio / (np.max(np.abs(audio)) + 1e-9) * 0.95
    path, wpath = _paths(text, engine, voice, speed)
    CACHE.mkdir(parents=True, exist_ok=True)
    # write to temporary names and rename: parallel renders may share lines, and a reader must never see
    # half a file (the words file goes last, since speak() treats "both exist" as "cached")
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.tmp.wav")
    sf.write(tmp, audio, SR)
    os.replace(tmp, path)
    wtmp = wpath.with_name(f"{wpath.name}.{os.getpid()}.tmp")
    wtmp.write_text(json.dumps(words))
    os.replace(wtmp, wpath)
    return audio, words


def speak_many(texts: list[str], engine: str | None = None, voice: str = "af_heart", speed: float = 0.92):
    """speak() for a whole lesson; batches engines that are slow to start."""
    engine = engine_for(voice, engine)
    if engine in WORKERS:
        missing = [t for t in dict.fromkeys(texts) if not all(p.exists() for p in _paths(t, engine, voice, speed))]
        if missing:
            _worker_batch(engine, missing, voice, speed)   # fails loudly: never publish with the wrong voice
    return [speak(t, engine, voice, speed) for t in texts]


def speak(text: str, engine: str | None = None, voice: str = "af_heart", speed: float = 0.92):
    """Return (mono float audio at SR, [[word, start_s, end_s], ...]) using an on-disk cache."""
    engine = engine_for(voice, engine)
    path, wpath = _paths(text, engine, voice, speed)
    if path.exists() and wpath.exists():
        audio, _ = sf.read(path)
        return audio, json.loads(wpath.read_text())
    if engine in WORKERS:
        _worker_batch(engine, [text], voice, speed)
        audio, _ = sf.read(path)
        return audio, json.loads(wpath.read_text())
    words = None
    if engine == "kokoro":
        try:
            audio, words = _kokoro(text, voice, speed)
        except Exception as e:  # pragma: no cover - environment dependent
            print(f"[tts] kokoro failed ({e!r}); falling back to macOS say")
            audio = _say(text, "Samantha", speed)
    else:
        audio = _say(text, voice, speed)
    return _store(text, engine, voice, speed, audio, words)
