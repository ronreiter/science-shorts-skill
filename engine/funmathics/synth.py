"""Royalty-free music and sound effects, synthesized from scratch with numpy.

Everything here is deterministic (seeded), so a lesson always gets the same
soundtrack, and nothing can trigger a YouTube Content ID claim.

Music: a cheerful, simple kids' loop - plucked ukulele-style strums, a round
bass, soft kick/clap/shaker and a sparse glockenspiel melody, over a
I-V-vi-IV progression with a little reverb.
"""
from __future__ import annotations

import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt

SR = 44100

# ---------------------------------------------------------------- helpers


def midi_hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def env_adsr(n: int, a=0.005, d=0.1, s=0.6, r=0.1, sr=SR) -> np.ndarray:
    a_n, d_n, r_n = int(a * sr), int(d * sr), int(r * sr)
    s_n = max(0, n - a_n - d_n - r_n)
    e = np.concatenate([
        np.linspace(0, 1, max(a_n, 1)),
        np.linspace(1, s, max(d_n, 1)),
        np.full(s_n, s),
        np.linspace(s, 0, max(r_n, 1)),
    ])
    return e[:n] if len(e) >= n else np.pad(e, (0, n - len(e)))


def exp_decay(n: int, tau: float, sr=SR) -> np.ndarray:
    return np.exp(-np.arange(n) / (tau * sr))


def lowpass(x, hz, order=2, sr=SR):
    return sosfilt(butter(order, hz, "low", fs=sr, output="sos"), x)


def highpass(x, hz, order=2, sr=SR):
    return sosfilt(butter(order, hz, "high", fs=sr, output="sos"), x)


def bandpass(x, lo, hi, order=2, sr=SR):
    return sosfilt(butter(order, [lo, hi], "band", fs=sr, output="sos"), x)


def place(buf: np.ndarray, snd: np.ndarray, t: float, gain=1.0, pan=0.0):
    """Mix mono `snd` into stereo `buf` (n, 2) at time t with equal-power pan."""
    i = int(t * SR)
    if i >= len(buf) or i + len(snd) <= 0:
        return
    if i < 0:
        snd, i = snd[-i:], 0
    snd = snd[: len(buf) - i]
    l = np.cos((pan + 1) * np.pi / 4)
    r = np.sin((pan + 1) * np.pi / 4)
    buf[i:i + len(snd), 0] += snd * gain * l
    buf[i:i + len(snd), 1] += snd * gain * r


def reverb(stereo: np.ndarray, seconds=1.4, wet=0.18, seed=7) -> np.ndarray:
    """Cheap convolution reverb with a synthetic decaying-noise impulse."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    out = stereo.copy()
    for ch in range(2):
        ir = rng.standard_normal(n) * exp_decay(n, seconds / 6)
        ir = lowpass(ir, 6000)
        ir[: int(0.012 * SR)] = 0  # pre-delay
        ir /= np.sqrt(np.sum(ir ** 2))
        out[:, ch] += wet * fftconvolve(stereo[:, ch], ir)[: len(stereo)]
    return out


# ---------------------------------------------------------------- instruments


def pluck(freq: float, dur: float, bright=0.5, seed=0) -> np.ndarray:
    """Karplus-Strong plucked string (ukulele-ish)."""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    p = max(2, int(SR / freq))
    buf = rng.uniform(-1, 1, p)
    buf = lowpass(buf, 1500 + 5000 * bright, order=1)
    out = np.empty(n)
    decay = 0.996
    # vectorised-ish KS: process one period at a time
    pos = 0
    while pos < n:
        m = min(p, n - pos)
        out[pos:pos + m] = buf[:m]
        nxt = decay * 0.5 * (buf + np.roll(buf, -1))
        buf = nxt
        pos += m
    out *= env_adsr(n, a=0.002, d=0.05, s=1.0, r=0.04)
    return highpass(out, 90) * 0.6


def glock(freq: float, dur=1.2) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    tone = (np.sin(2 * np.pi * freq * t) * exp_decay(n, 0.45)
            + 0.35 * np.sin(2 * np.pi * freq * 2.76 * t) * exp_decay(n, 0.12)
            + 0.15 * np.sin(2 * np.pi * freq * 5.4 * t) * exp_decay(n, 0.05))
    tone[: int(0.002 * SR)] *= np.linspace(0, 1, int(0.002 * SR))
    return tone * 0.5


def bass(freq: float, dur: float) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    tone = np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(2 * np.pi * 2 * freq * t)
    return tone * env_adsr(n, a=0.008, d=0.15, s=0.55, r=0.06) * 0.55


def kick() -> np.ndarray:
    n = int(0.3 * SR)
    t = np.arange(n) / SR
    f = 50 + 90 * np.exp(-t * 35)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * exp_decay(n, 0.09) * 0.9


def clap(seed=1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(0.22 * SR)
    noise = bandpass(rng.standard_normal(n), 900, 4000)
    e = exp_decay(n, 0.05)
    for k in (0.0, 0.011, 0.022):  # three quick bursts = hand clap
        i = int(k * SR)
        e[i:i + 80] += 0.8
    return noise * e * 0.35


def shaker(seed=2, accent=1.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(0.08 * SR)
    return highpass(rng.standard_normal(n), 6000) * env_adsr(n, 0.01, 0.03, 0.3, 0.03) * 0.12 * accent


# ---------------------------------------------------------------- music

# Ukulele-friendly voicings (MIDI) in C major. Chords: I V vi IV
CHORDS = {
    "C": ([60, 64, 67, 72], 48),
    "G": ([59, 62, 67, 71], 43),
    "Am": ([57, 60, 64, 69], 45),
    "F": ([57, 60, 65, 69], 41),
    "Dm": ([57, 62, 65, 69], 50),
    "Em": ([59, 64, 67, 71], 52),
}
PROGRESSIONS = [
    ["C", "G", "Am", "F"],
    ["C", "F", "G", "C"],
    ["F", "G", "Em", "Am"],
    ["C", "Am", "F", "G"],
]
# strum pattern on 8th notes: D, -, D, U, -, U, D, U
STRUM = [(0, "D"), (2, "D"), (3, "U"), (5, "U"), (6, "D"), (7, "U")]
PENTA = [0, 2, 4, 7, 9]


def make_music(duration: float, bpm: float = 104, seed: int = 0, transpose: int = 0,
               style: str = "happy") -> np.ndarray:
    fn = {"happy": _music_happy, "calm": _music_calm, "mystic": _music_mystic,
          "synthwave": _music_synthwave, "ambient": _music_ambient}.get(style)
    if fn is None:
        raise ValueError(f"unknown music style {style!r}")
    out = fn(duration, bpm, seed, transpose)
    out = out[: int((duration + 0.05) * SR)]
    fade = int(1.2 * SR)
    out[-fade:] *= np.linspace(1, 0, fade)[:, None] ** 2
    return out / (np.max(np.abs(out)) + 1e-9) * 0.9


def _music_happy(duration: float, bpm: float = 104, seed: int = 0,
                 transpose: int = 0) -> np.ndarray:
    """Return a stereo float array (n, 2) of cheerful background music.

    The arrangement builds: intro (strums only) -> full groove -> lighter
    middle -> full groove, and always ends on a final tonic strum.
    """
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    bar = 4 * beat
    n_bars = int(np.ceil(duration / bar)) + 1
    total = n_bars * bar + 3.0
    out = np.zeros((int(total * SR), 2))
    progs = [PROGRESSIONS[seed % len(PROGRESSIONS)],
             PROGRESSIONS[(seed + 1) % len(PROGRESSIONS)]]

    # one melody motif per section, re-used so it is catchy
    def motif():
        notes = []
        for step in range(8):
            if rng.random() < 0.55:
                notes.append((step, PENTA[rng.integers(0, 5)] + 72 + 12 * (rng.random() < 0.2)))
        return notes or [(0, 76)]

    motifs = [motif(), motif()]
    last_bar = int(duration // bar)

    for b in range(n_bars):
        t0 = b * bar
        if t0 > duration:
            break
        section = (b // 4) % 4  # 0 intro-ish, 1 full, 2 light, 3 full
        prog = progs[1 if section == 2 else 0]
        name = prog[b % 4] if b < last_bar else "C"
        voicing, root = CHORDS[name]
        voicing = [v + transpose for v in voicing]
        root += transpose
        final = b >= last_bar

        # ukulele strums
        if final:
            for k, m in enumerate(voicing):
                place(out, pluck(midi_hz(m), 2.5, 0.6, seed=b * 10 + k), t0 + k * 0.02, 0.5, -0.2)
        else:
            for step, d in STRUM:
                ts = t0 + step * beat / 2 + rng.normal(0, 0.004)
                strings = voicing if d == "D" else voicing[::-1]
                g = 0.42 if d == "D" else 0.28
                for k, m in enumerate(strings):
                    place(out, pluck(midi_hz(m), beat * 1.2, 0.45 if d == "D" else 0.7,
                                     seed=b * 100 + step * 10 + k),
                          ts + k * 0.012, g, -0.25)

        # bass: root on 1, fifth on 3 (sparser in intro)
        if b >= 1 or final:
            place(out, bass(midi_hz(root), beat * (4 if final else 1.6)), t0, 0.7)
            if not final and section != 2:
                place(out, bass(midi_hz(root + 7), beat * 1.6), t0 + 2 * beat, 0.55)

        # drums
        if not final and b >= 2:
            for q in range(4):
                tq = t0 + q * beat
                if q in (0, 2) and section != 2:
                    place(out, kick(), tq, 0.6)
                if q in (1, 3):
                    place(out, clap(seed=b * 4 + q), tq, 0.45 if section != 2 else 0.25, 0.15)
            for e in range(8):
                place(out, shaker(seed=b * 8 + e, accent=1.0 if e % 2 else 0.6),
                      t0 + e * beat / 2, 1.0, 0.4)

        # sparse glockenspiel melody in the "full" sections
        if section in (1, 3) and not final:
            for step, m in motifs[(b // 2) % 2]:
                if b % 2 == 1 and step >= 6:
                    continue  # leave breathing room
                place(out, glock(midi_hz(m + transpose)), t0 + step * beat / 2, 0.16, 0.3)

    return reverb(out, wet=0.16)


# ---- extra instruments for the other styles


def epiano(freq: float, dur: float) -> np.ndarray:
    """Soft electric piano (Rhodes-ish): sine + bell tine, slow decay, light tremolo."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    tone = (np.sin(2 * np.pi * freq * t) + 0.18 * np.sin(2 * np.pi * 2 * freq * t) * exp_decay(n, 0.3)
            + 0.08 * np.sin(2 * np.pi * 7.1 * freq * t) * exp_decay(n, 0.03))
    trem = 1 + 0.12 * np.sin(2 * np.pi * 4.5 * t)
    return tone * trem * env_adsr(n, 0.01, 0.6, 0.45, 0.4) * exp_decay(n, 2.2) * 0.4


def pad(freqs, dur: float, cutoff=1400.0, attack=0.6) -> np.ndarray:
    """Warm detuned-saw pad."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for f in freqs:
        for det in (-0.004, 0.0, 0.004):
            out += 2 * ((f * (1 + det) * t) % 1) - 1
    out = lowpass(out / (3 * len(freqs)), cutoff, order=2)
    return out * env_adsr(n, attack, 0.3, 0.85, min(0.8, dur / 3))


def pulse(freq: float, dur: float, duty=0.3, cutoff=2600.0, tau=0.12) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    w = np.where((freq * t) % 1 < duty, 1.0, -1.0)
    return lowpass(w, cutoff, order=2) * exp_decay(n, tau) * env_adsr(n, 0.003, 0.05, 1.0, 0.02) * 0.35


def saw_bass(freq: float, dur: float, cutoff=420.0) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    w = 2 * ((freq * t) % 1) - 1
    return lowpass(w, cutoff, order=2) * env_adsr(n, 0.005, 0.12, 0.6, 0.05) * 0.7


def hat(seed=0, length=0.05, gain=0.08) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(length * SR)
    return highpass(rng.standard_normal(n), 7000) * exp_decay(n, length / 4) * gain


def snare_soft(seed=0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(0.3 * SR)
    t = np.arange(n) / SR
    body = np.sin(2 * np.pi * 190 * t) * exp_decay(n, 0.04) * 0.5
    noise = bandpass(rng.standard_normal(n), 1200, 6000) * exp_decay(n, 0.09) * 0.4
    return (body + noise) * 0.5


def vinyl(n: int, seed=0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    hiss = lowpass(rng.standard_normal(n), 3000) * 0.006
    clicks = np.zeros(n)
    idx = rng.integers(0, n, size=max(1, n // SR * 4))
    clicks[idx] = rng.uniform(0.02, 0.08, size=len(idx)) * rng.choice([-1, 1], size=len(idx))
    return hiss + lowpass(clicks, 4000)


# ---- calm: lo-fi, minor key, slower, a little melancholic


def _music_calm(duration, bpm=76, seed=0, transpose=0):
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    bar = 4 * beat
    n_bars = int(np.ceil(duration / bar)) + 1
    out = np.zeros((int((n_bars * bar + 3) * SR), 2))
    progs = [[("Am7", [57, 60, 64, 67], 45), ("Fmaj7", [57, 60, 64, 65], 41),
              ("Cmaj7", [55, 59, 60, 64], 48), ("G6", [55, 59, 62, 64], 43)],
             [("Am7", [57, 60, 64, 67], 45), ("Dm7", [57, 60, 62, 65], 50),
              ("Fmaj7", [57, 60, 64, 65], 41), ("Em7", [55, 59, 62, 64], 52)]]
    prog = progs[seed % 2]
    penta = [57, 60, 62, 64, 67, 69, 72, 74, 76]
    last = int(duration // bar)
    swing = beat * 0.08
    for b in range(n_bars):
        t0 = b * bar
        if t0 > duration:
            break
        _, voicing, root = prog[b % 4] if b < last else prog[0]
        voicing = [v + transpose for v in voicing]
        root += transpose
        final = b >= last
        # e-piano chords: beat 1 and the "and" of 2 (syncopated)
        for tt, g in ((0, 0.5), (1.5 * beat, 0.32)) if not final else ((0, 0.5),):
            for k, m in enumerate(voicing):
                place(out, epiano(midi_hz(m), bar * (1.6 if final else 0.9)), t0 + tt + k * 0.012, g, -0.15)
        place(out, bass(midi_hz(root - 12), bar * (1.2 if final else 0.9)), t0, 0.55)
        if not final and b >= 1:
            # boom-bap drums, laid back
            place(out, kick(), t0, 0.45)
            place(out, kick(), t0 + 2.5 * beat, 0.35)
            place(out, snare_soft(b * 2), t0 + beat + 0.015, 0.45, 0.1)
            place(out, snare_soft(b * 2 + 1), t0 + 3 * beat + 0.015, 0.45, 0.1)
            for e in range(8):
                place(out, hat(b * 8 + e, gain=0.06 if e % 2 else 0.09), t0 + e * beat / 2 + (swing if e % 2 else 0),
                      1.0, 0.35)
        # sparse felt-piano melody every other bar
        if b % 2 == 1 and not final and b >= 2:
            for step in sorted(rng.choice(8, size=3, replace=False)):
                place(out, epiano(midi_hz(penta[rng.integers(0, len(penta))] + 12 + transpose), 1.2),
                      t0 + step * beat / 2, 0.22, 0.25)
    out[:, 0] += vinyl(len(out), seed)
    out[:, 1] += vinyl(len(out), seed + 1)
    for ch in range(2):
        out[:, ch] = lowpass(out[:, ch], 4200)  # warm, dusty
    return reverb(out, seconds=1.8, wet=0.2)


# ---- mystic: dreamy harp arpeggios over a pad, celesta twinkles, big reverb


def _music_mystic(duration, bpm=84, seed=0, transpose=0):
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    bar = 4 * beat
    n_bars = int(np.ceil(duration / bar)) + 1
    out = np.zeros((int((n_bars * bar + 4) * SR), 2))
    prog = [([52, 59, 62, 66, 67], 40), ([48, 55, 59, 62, 66], 36),
            ([50, 57, 62, 64, 66], 38), ([47, 54, 59, 62, 66], 35)]  # Em9 Cmaj7#11 Dadd9 Bm7
    last = int(duration // bar)
    for b in range(n_bars):
        t0 = b * bar
        if t0 > duration:
            break
        chord, root = prog[b % 4] if b < last else prog[0]
        chord = [c + transpose for c in chord]
        final = b >= last
        place(out, pad([midi_hz(c) for c in chord[:4]], bar * (1.8 if final else 1.15), cutoff=1100, attack=0.7),
              t0, 0.45)
        place(out, bass(midi_hz(root + transpose), bar * 1.1), t0, 0.35)
        if not final:
            # harp: up-and-down arpeggio in 8ths over two octaves
            tones = chord + [c + 12 for c in chord[1:]]
            seq = tones + tones[-2:0:-1]
            for e in range(8):
                m = seq[(e + b * 3) % len(seq)]
                pan = -0.4 + 0.8 * (e / 7)
                place(out, pluck(midi_hz(m), 1.4, bright=0.85, seed=b * 50 + e), t0 + e * beat / 2, 0.35, pan)
            if b % 2 == 0:
                for _ in range(2):
                    m = chord[rng.integers(1, len(chord))] + 24
                    place(out, glock(midi_hz(m), 1.6), t0 + rng.integers(0, 8) * beat / 2, 0.12,
                          rng.uniform(-0.5, 0.5))
        else:
            for k, c in enumerate(chord):
                place(out, pluck(midi_hz(c + 12), 3.0, 0.8, seed=900 + k), t0 + k * 0.08, 0.35, -0.3 + 0.15 * k)
        if b % 4 == 0:  # soft low "boom" marking each phrase
            n = int(1.5 * SR)
            tt = np.arange(n) / SR
            place(out, np.sin(2 * np.pi * 55 * tt) * exp_decay(n, 0.4) * 0.5, t0, 0.5)
    return reverb(out, seconds=3.0, wet=0.38)


# ---- synthwave: darker, driving but cool - for the teen/adult space theme


def _music_synthwave(duration, bpm=96, seed=0, transpose=0):
    beat = 60.0 / bpm
    bar = 4 * beat
    n_bars = int(np.ceil(duration / bar)) + 1
    out = np.zeros((int((n_bars * bar + 3) * SR), 2))
    prog = [([57, 60, 64], 45), ([53, 57, 60], 41), ([48, 52, 55], 36), ([55, 59, 62], 43)]  # Am F C G
    last = int(duration // bar)
    for b in range(n_bars):
        t0 = b * bar
        if t0 > duration:
            break
        chord, root = prog[b % 4] if b < last else prog[0]
        chord = [c + transpose for c in chord]
        root += transpose
        final = b >= last
        section = (b // 4) % 4
        place(out, pad([midi_hz(c) for c in chord], bar * (2.0 if final else 1.05), cutoff=1600, attack=0.25),
              t0, 0.4)
        if final:
            place(out, saw_bass(midi_hz(root - 12), 2.5), t0, 0.5)
            continue
        # 16th-note arpeggio, ping-pong panned, filter opens over the phrase
        arp = chord + [chord[0] + 12]
        for s16 in range(16):
            if section == 0 and b < 2 and s16 % 2:
                continue
            m = arp[s16 % 4] + 12
            cut = 1800 + 1600 * ((b % 4) / 3)
            place(out, pulse(midi_hz(m), beat / 2, cutoff=cut), t0 + s16 * beat / 4, 0.32,
                  -0.45 if s16 % 2 else 0.45)
        # driving 8th-note octave bass
        if b >= 1:
            for e in range(8):
                place(out, saw_bass(midi_hz(root - 12 + (12 if e % 2 else 0)), beat / 2 * 0.9), t0 + e * beat / 2, 0.5)
        # four-on-the-floor kick, clap on 2 & 4, off-beat hats
        if b >= 2 and section != 2:
            for q in range(4):
                place(out, kick(), t0 + q * beat, 0.55)
                if q in (1, 3):
                    place(out, clap(seed=b * 4 + q), t0 + q * beat, 0.4, 0.1)
                place(out, hat(b * 4 + q, 0.06, 0.08), t0 + q * beat + beat / 2, 1.0, 0.3)
    # gentle side-chain pump from the kick for that synthwave feel
    t = np.arange(len(out)) / SR
    pump = 0.75 + 0.25 * np.clip(((t % beat) / (beat * 0.45)), 0, 1)
    out *= pump[:, None]
    return reverb(out, seconds=2.2, wet=0.24)


def soft_pad(freqs, dur: float, attack=2.5, release=3.0, cutoff=900.0, seed=0) -> np.ndarray:
    """Very soft pad: detuned sines and triangles with a slow swell, no bite."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(seed)
    out = np.zeros(n)
    for f in freqs:
        for det in (-0.003, 0.0, 0.003):
            ph = rng.uniform(0, 1)
            fr = f * (1 + det)
            out += np.sin(2 * np.pi * (fr * t + ph))
            out += 0.35 * (2 * np.abs(2 * ((fr * t + ph) % 1) - 1) - 1)     # triangle, a little warmth
    out = lowpass(out / (3 * len(freqs)), cutoff, order=2)
    env = np.minimum(1, t / attack) * np.minimum(1, (dur - t) / release).clip(0, 1)
    breath = 1 + 0.12 * np.sin(2 * np.pi * t / rng.uniform(5, 8) + rng.uniform(0, 6))
    return out * env * breath


def _music_ambient(duration, bpm=60, seed=0, transpose=0):
    """Ambient bed for narration: slow overlapping chords, a low drone, an airy wash and rare soft
    shimmer tones. No drums, no arpeggios, no melody, so it sits under the voice."""
    rng = np.random.default_rng(seed)
    n = int((duration + 6) * SR)
    out = np.zeros((n, 2))
    sets = [
        [[50, 57, 62, 64, 69], [46, 53, 58, 62, 65], [43, 50, 55, 57, 62], [48, 55, 60, 64, 67]],   # Dsus2 Bb Gsus2 C
        [[45, 52, 57, 59, 64], [41, 48, 53, 57, 60], [48, 55, 60, 62, 67], [43, 50, 55, 59, 62]],   # Asus2 F Csus2 G
        [[52, 59, 64, 66, 71], [48, 55, 60, 64, 67], [45, 52, 57, 59, 64], [50, 57, 62, 66, 69]],   # Esus2 C Asus2 D
    ]
    prog = sets[seed % len(sets)]
    step = 8.0                                   # a new chord every 8 s, each overlapping the next
    t0, k = 0.0, 0
    while t0 < duration:
        chord = [c + transpose for c in prog[k % len(prog)]]
        dur = step + 4.0
        place(out, soft_pad([midi_hz(c) for c in chord], dur, attack=2.8, release=3.5, seed=seed * 31 + k), t0, 0.55,
              pan=0.25 * np.sin(k))
        # low drone on the chord root, an octave down
        root = midi_hz(chord[0] - 12)
        m = int(dur * SR)
        tt = np.arange(m) / SR
        drone = (np.sin(2 * np.pi * root * tt) + 0.3 * np.sin(2 * np.pi * 2 * root * tt))
        drone *= np.minimum(1, tt / 3) * np.minimum(1, (dur - tt) / 3).clip(0, 1)
        place(out, drone, t0, 0.22)
        # an occasional soft high shimmer: one quiet sine bell, never a tune
        if rng.random() < 0.6:
            f = midi_hz(rng.choice(chord) + 24)
            m2 = int(5 * SR)
            tt2 = np.arange(m2) / SR
            bell = np.sin(2 * np.pi * f * tt2) * np.minimum(1, tt2 / 0.8) * np.exp(-tt2 / 1.8)
            place(out, bell, t0 + rng.uniform(1.5, 5.0), 0.05, pan=rng.uniform(-0.6, 0.6))
        t0 += step
        k += 1
    # airy wash: band-limited noise that swells slowly
    noise = rng.standard_normal(n)
    air = bandpass(noise, 220, 1500, order=2) * 0.035
    tt = np.arange(n) / SR
    air *= 0.6 + 0.4 * np.sin(2 * np.pi * tt / 11.0) ** 2
    out[:, 0] += air
    out[:, 1] += np.roll(air, int(0.013 * SR))
    fade = int(2.5 * SR)
    out[:fade] *= np.linspace(0, 1, fade)[:, None]
    return reverb(out, seconds=4.5, wet=0.45, seed=seed + 3)


# ---------------------------------------------------------------- sound effects


def sfx(name: str, pitch: int = 0, seed: int = 0) -> np.ndarray:
    """Return a mono sound effect. `pitch` is a scale-step offset (for rising pops)."""
    rng = np.random.default_rng(seed)
    if name == "pop":
        # bubbly pop, tuned to the C major pentatonic so a row of pops is a melody
        m = 72 + PENTA[pitch % 5] + 12 * (pitch // 5)
        f0 = midi_hz(m)
        n = int(0.16 * SR)
        t = np.arange(n) / SR
        f = f0 * (0.6 + 0.4 * (1 - np.exp(-t * 60)))
        ph = 2 * np.pi * np.cumsum(f) / SR
        s = np.sin(ph) * exp_decay(n, 0.04) + 0.3 * np.sin(2 * ph) * exp_decay(n, 0.02)
        return s * 0.6
    if name == "pop_big":
        return np.concatenate([sfx("pop", 2), np.zeros(10)]) * 0.6 + np.pad(sfx("pop", 7), (0, 10)) * 0.6
    if name == "whoosh":
        n = int(0.55 * SR)
        noise = rng.standard_normal(n)
        t = np.linspace(0, 1, n)
        # sweep a band-pass up then down by mixing two filtered copies
        lo = bandpass(noise, 300, 1200)
        hi = bandpass(noise, 1500, 5000)
        mix = lo * (1 - t) + hi * t
        return mix * np.sin(np.pi * t) ** 2 * 0.35
    if name == "swish":  # short soft whoosh for text
        n = int(0.3 * SR)
        t = np.linspace(0, 1, n)
        return bandpass(rng.standard_normal(n), 2000, 7000) * np.sin(np.pi * t) ** 3 * 0.18
    if name == "ding":
        n = int(1.6 * SR)
        t = np.arange(n) / SR
        f = midi_hz(84)
        s = sum(a * np.sin(2 * np.pi * f * k * t) * exp_decay(n, d)
                for k, a, d in [(1, 1, 0.6), (2.0, 0.4, 0.3), (3.01, 0.25, 0.15), (4.2, 0.1, 0.08)])
        return s * 0.45
    if name == "chime":  # rising arpeggio
        out = np.zeros(int(1.6 * SR))
        for k, m in enumerate([72, 76, 79, 84]):
            g = glock(midi_hz(m), 1.2)
            i = int(k * 0.08 * SR)
            out[i:i + len(g)] += g[: len(out) - i]
        return out * 0.8
    if name == "boing":
        n = int(0.6 * SR)
        t = np.arange(n) / SR
        f = 180 + 220 * (1 - np.exp(-t * 8)) + 35 * np.sin(2 * np.pi * 14 * t) * np.exp(-t * 4)
        ph = 2 * np.pi * np.cumsum(f) / SR
        return np.sin(ph) * exp_decay(n, 0.2) * 0.55
    if name == "thud":
        n = int(0.35 * SR)
        t = np.arange(n) / SR
        f = 45 + 80 * np.exp(-t * 25)
        ph = 2 * np.pi * np.cumsum(f) / SR
        body = np.sin(ph) * exp_decay(n, 0.08)
        tick = lowpass(rng.standard_normal(n), 2500) * exp_decay(n, 0.01) * 0.3
        return (body + tick) * 0.8
    if name == "sparkle":
        out = np.zeros(int(1.4 * SR))
        for k in range(14):
            m = 84 + PENTA[rng.integers(0, 5)] + 12 * rng.integers(0, 2)
            g = glock(midi_hz(m), 0.5) * 0.5
            i = int(rng.uniform(0, 0.8) * SR)
            out[i:i + len(g)] += g[: len(out) - i]
        return out * 0.6
    if name == "tada":
        n = int(1.8 * SR)
        t = np.arange(n) / SR
        out = np.zeros(n)
        for m in (60, 64, 67, 72):  # brassy C major chord, short pickup then hold
            f = midi_hz(m)
            saw = 2 * ((f * t) % 1) - 1
            out += saw
        out = lowpass(out, 2200, order=2)
        e = np.concatenate([env_adsr(int(0.12 * SR), 0.005, 0.05, 0.5, 0.03),
                            env_adsr(n - int(0.12 * SR), 0.01, 0.3, 0.6, 0.5)])
        return out * e * 0.12
    if name == "click":
        n = int(0.05 * SR)
        return bandpass(rng.standard_normal(n), 1500, 6000) * exp_decay(n, 0.006) * 0.7
    if name == "blip":
        n = int(0.09 * SR)
        t = np.arange(n) / SR
        return np.sin(2 * np.pi * midi_hz(88 + pitch) * t) * exp_decay(n, 0.03) * 0.35
    if name == "pour":  # water trickling into a glass: filtered noise plus little rising bubbles
        n = int(1.4 * SR)
        t = np.linspace(0, 1, n)
        stream = bandpass(rng.standard_normal(n), 500, 2600) * 0.12 * np.sin(np.pi * t) ** 0.6
        out = stream
        for k in range(16):
            i = int(rng.uniform(0, 1.2) * SR)
            m = int(0.05 * SR)
            tt = np.arange(m) / SR
            f = rng.uniform(500, 1100) * (1 + 3 * tt / 0.05)
            b = np.sin(2 * np.pi * np.cumsum(f) / SR) * exp_decay(m, 0.012) * 0.1
            out[i:i + m] += b[: max(0, min(m, n - i))]
        return out
    raise ValueError(f"unknown sfx: {name}")


SFX_GAIN = {
    "pop": 0.55, "pop_big": 0.7, "whoosh": 0.5, "swish": 0.6, "ding": 0.55,
    "chime": 0.6, "boing": 0.6, "thud": 0.8, "sparkle": 0.55, "tada": 0.7,
    "click": 0.7, "blip": 0.5,
}
