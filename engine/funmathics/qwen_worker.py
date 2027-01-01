"""Qwen3-TTS narration worker, run in its own uv environment (it needs a newer torch than Kokoro).

  uv run --no-project --python 3.12 --with qwen-tts==0.1.1 --with "setuptools<81" \
      python qwen_worker.py jobs.json

jobs.json: {"speaker": "aiden", "instruct": "", "jobs": [{"text": ..., "wav": ..., "words": ...}, ...]}
Writes each wav (model sample rate) and a words json [[word, start, end], ...] aligned to the script text
using Whisper word timestamps.
"""
import difflib
import gc
import json
import re
import sys

import numpy as np
import soundfile as sf
import torch

MODEL = "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
ASR = "openai/whisper-small.en"


ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen " \
       "sixteen seventeen eighteen nineteen".split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def num_words(n):
    if n < 20:
        return [ONES[n]]
    if n < 100:
        return [TENS[n // 10]] + ([ONES[n % 10]] if n % 10 else [])
    if n < 1000:
        return [ONES[n // 100], "hundred"] + (num_words(n % 100) if n % 100 else [])
    if n < 1_000_000:
        return num_words(n // 1000) + ["thousand"] + (num_words(n % 1000) if n % 1000 else [])
    return [str(n)]


def norm(w):
    return re.sub(r"[^a-z0-9']", "", w.lower())


def spoken(heard):
    """Whisper writes '27' and '3³'; expand digits so they compare with the script's spelled-out words."""
    out = []
    expanded = []
    for w, s, e in heard:  # "3x3" / "3×3" -> 3 by 3
        m = re.fullmatch(r"\W*(\d+)\s*[x×]\s*(\d+)\W*", w)
        if m:
            third = (e - s) / 3
            expanded += [[m.group(1), s, s + third], ["by", s + third, s + 2 * third], [m.group(2), s + 2 * third, e]]
        else:
            expanded.append([w, s, e])
    for w, s, e in expanded:
        m = re.fullmatch(r"\W*(\d{1,3}(?:,\d{3})*|\d+)\W*", w)
        if m:
            parts = num_words(int(m.group(1).replace(",", "")))
            step = (e - s) / len(parts)
            out += [[p, s + i * step, s + (i + 1) * step] for i, p in enumerate(parts)]
        else:
            out.append([w, s, e])
    return out


def align(text, heard, dur):
    """Map Whisper's words (with times) onto the script's words; interpolate the ones it missed."""
    script = re.findall(r"[\w']+", text)
    a = [norm(w) for w in script]
    b = [norm(w) for w, _, _ in heard]
    times = [None] * len(script)
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            _, s, e = heard[blk.b + k]
            times[blk.a + k] = [s, e]
    i = 0
    while i < len(script):
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < len(script) and times[j] is None:
            j += 1
        t0 = times[i - 1][1] if i > 0 else 0.0
        t1 = times[j][0] if j < len(script) else dur
        span = sum(len(w) for w in script[i:j]) or 1
        t = t0
        for k in range(i, j):
            d = (t1 - t0) * len(script[k]) / span
            times[k] = [t, t + d]
            t += d
        i = j
    return [[w, round(s, 3), round(e, 3)] for w, (s, e) in zip(script, times)]


def main():
    spec = json.load(open(sys.argv[1]))
    from qwen_tts import Qwen3TTSModel
    from transformers import pipeline

    dev = "mps" if torch.backends.mps.is_available() else ("cuda" if torch.cuda.is_available() else "cpu")
    # float32: bfloat16 on MPS sometimes never emits the stop token (runaway or truncated lines)
    def load():
        kw = dict(device_map=dev, dtype=torch.float32 if dev == "mps" else torch.bfloat16)
        try:
            return Qwen3TTSModel.from_pretrained(MODEL, attn_implementation="eager", **kw)
        except (TypeError, ValueError):
            return Qwen3TTSModel.from_pretrained(MODEL, **kw)

    def free():
        gc.collect()
        if dev == "mps":
            torch.mps.empty_cache()

    tts = load()
    asr = pipeline("automatic-speech-recognition", model=ASR, device=dev)
    kw = {"instruct": [spec["instruct"]]} if spec.get("instruct") else {}
    if spec.get("temperature"):
        # low temperature = the same steady delivery on every line (talker and sub-talker alike)
        kw.update(temperature=spec["temperature"], subtalker_temperature=spec["temperature"])
    for job in spec["jobs"]:
        text = job["text"]
        n = len(re.findall(r"[\w']+", text))
        best = None
        for attempt in range(4):
            torch.manual_seed(1234 + attempt)
            try:
                # cap the take at about twice its natural length (12 codec frames a second): a runaway
                # take otherwise grows to the model's limit and its memory balloons to tens of GB
                cap = int(12 * (n / 1.2 + 3))
                out, sr = tts.generate_custom_voice(text=[text], speaker=[spec["speaker"]],
                                                    language=["English"], max_new_tokens=cap, **kw)
            except RuntimeError as e:
                # MPS can get into a bad numeric state; a fresh model recovers it
                print(f"[qwen] attempt {attempt + 1} failed ({e}); reloading model", flush=True)
                del tts, e
                free()
                tts = load()
                continue
            w = np.asarray(out[0], dtype=np.float32)
            dur = len(w) / sr
            import librosa
            r = asr({"raw": librosa.resample(w, orig_sr=sr, target_sr=16000), "sampling_rate": 16000},
                    return_timestamps="word")
            heard = spoken([[c["text"].strip(), c["timestamp"][0] or 0.0,
                             c["timestamp"][1] or c["timestamp"][0] or 0.0] for c in r.get("chunks", [])])
            want = [norm(x) for x in re.findall(r"[\w']+", text)]
            got = [norm(x) for x, _, _ in heard]
            sim = difflib.SequenceMatcher(None, want, got, autojunk=False).ratio()
            wps = n / max(dur, 0.1)
            score = sim - (0 if 1.2 <= wps <= 5.2 else 1)
            print(f"[qwen] {text[:48]!r}: {dur:.1f}s, {wps:.1f} words/s, match {sim:.2f}"
                  + ("" if sim >= 0.75 else f"  heard: {' '.join(got)!r}"), flush=True)
            del out, r
            free()
            if best is None or score > best[0]:
                best = (score, w, sr, heard)
            if sim >= 0.75 and 1.2 <= wps <= 5.2:
                break
        if best is None or best[0] < 0.5:
            raise SystemExit(f"could not synthesize a clean take of: {text!r}")
        _, w, sr, heard = best
        free()
        sf.write(job["wav"], w, sr)
        json.dump(align(text, heard, len(w) / sr), open(job["words"], "w"))


if __name__ == "__main__":
    main()
