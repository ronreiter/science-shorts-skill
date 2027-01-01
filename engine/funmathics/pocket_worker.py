"""Kyutai Pocket TTS narration worker, run in its own uv environment.

  uv run --no-project --python 3.12 --with pocket-tts==4.0.1 --with soundfile --with "tokenizers<0.23" \
      --with transformers --with librosa python pocket_worker.py jobs.json

jobs.json: {"voice": "caro_davy", "temperature": 0.5, "jobs": [{"text": ..., "wav": ..., "words": ...}, ...]}

Pocket TTS is a small (~100M) English model that runs on the CPU. A voice is a short audio prompt; the
same prompt state is reused for every line, so the narrator sounds the same from line to line. Each take is
checked by Whisper (as in the Qwen worker) and regenerated if it is garbled, and Whisper's word timestamps
give the caption timings.
"""
import difflib
import json
import re
import sys

import librosa
import numpy as np
import soundfile as sf
import torch

from qwen_worker import ASR, align, norm, spoken   # same alignment and number handling as the Qwen worker


def main():
    spec = json.load(open(sys.argv[1]))
    from pocket_tts import TTSModel
    from transformers import pipeline

    model = TTSModel.load_model(temp=spec.get("temperature", 0.5))
    state = model.get_state_for_audio_prompt(spec["voice"])
    dev = "mps" if torch.backends.mps.is_available() else "cpu"
    asr = pipeline("automatic-speech-recognition", model=ASR, device=dev)
    for job in spec["jobs"]:
        text = job["text"]
        n = len(re.findall(r"[\w']+", text))
        best = None
        for attempt in range(4):
            torch.manual_seed(4321 + attempt)
            w = model.generate_audio(state, text).numpy().astype(np.float32)
            sr = model.sample_rate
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
            print(f"[pocket] {text[:48]!r}: {dur:.1f}s, {wps:.1f} words/s, match {sim:.2f}"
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
