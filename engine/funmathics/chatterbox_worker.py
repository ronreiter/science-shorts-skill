"""Chatterbox TTS (Resemble AI, MIT licence) narration worker, run in its own uv environment.

  uv run --no-project --python 3.12 --with chatterbox-tts==0.1.7 --with soundfile python chatterbox_worker.py jobs.json

jobs.json: {"voice": "default" | "<path to a reference wav>", "exaggeration": 0.4, "cfg": 0.45,
            "jobs": [{"text": ..., "wav": ..., "words": ...}, ...]}

"default" is Chatterbox's own built-in voice. A reference wav clones that voice (use only voices you have
the right to use). exaggeration sets how expressive the delivery is (0.25 calm .. 0.7 lively); cfg sets the
pacing (lower = slower, more deliberate). Every take is checked by Whisper and regenerated if a word is
wrong; Whisper's word timestamps give the caption timings.
"""
import difflib
import json
import re
import sys

import librosa
import numpy as np
import soundfile as sf
import torch

from qwen_worker import ASR, align, norm, spoken   # same alignment and number handling as the other workers


def main():
    spec = json.load(open(sys.argv[1]))
    from chatterbox.tts import ChatterboxTTS
    from transformers import pipeline
    dev = "mps" if torch.backends.mps.is_available() else "cpu"
    model = ChatterboxTTS.from_pretrained(device=dev)
    ref = None if spec.get("voice", "default") == "default" else spec["voice"]
    ex, cfg = spec.get("exaggeration", 0.4), spec.get("cfg", 0.45)
    asr = pipeline("automatic-speech-recognition", model=ASR, device=dev)
    for job in spec["jobs"]:
        text = job["text"]
        n = len(re.findall(r"[\w']+", text))
        best = None
        for attempt in range(4):
            torch.manual_seed(1234 + attempt)
            w = model.generate(text, audio_prompt_path=ref, exaggeration=ex, cfg_weight=cfg)
            w = w.squeeze().cpu().numpy().astype(np.float32)
            sr = model.sr
            dur = len(w) / sr
            r = asr({"raw": librosa.resample(w, orig_sr=sr, target_sr=16000), "sampling_rate": 16000},
                    return_timestamps="word")
            heard = spoken([[c["text"].strip(), c["timestamp"][0] or 0.0,
                             c["timestamp"][1] or c["timestamp"][0] or 0.0] for c in r.get("chunks", [])])
            want = [norm(x) for x in re.findall(r"[\w']+", text)]
            got = [norm(x) for x, _, _ in heard]
            sim = difflib.SequenceMatcher(None, want, got, autojunk=False).ratio()
            wps = n / max(dur, 0.1)
            score = sim - (0 if 1.2 <= wps <= 5.2 else 1)
            print(f"[chatterbox] {text[:48]!r}: {dur:.1f}s, {wps:.1f} words/s, match {sim:.2f}"
                  + ("" if sim >= 0.75 else f"  heard: {' '.join(got)!r}"), flush=True)
            if best is None or score > best[0]:
                best = (score, w, sr, heard)
            if sim >= 0.75 and 1.2 <= wps <= 5.2:
                break
        if best[0] < 0.5:
            raise SystemExit(f"could not synthesize a clean take of: {text!r}")
        _, w, sr, heard = best
        sf.write(job["wav"], w, sr)
        json.dump(align(text, heard, len(w) / sr), open(job["words"], "w"))


if __name__ == "__main__":
    main()
