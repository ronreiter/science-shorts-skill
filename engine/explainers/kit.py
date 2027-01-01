"""Shared look and timing for FunMathics 2D explainers (Manim Community 0.19).

Every explainer scene subclasses Explainer and writes `build()`. The narration timing (made by
funmathics/explain.py) is loaded from $FM_TIMING, so a scene can say "when the word 'electron' is spoken,
do this":

    class Video(Explainer):
        def build(self):
            self.hook()                                   # big question, then it becomes the header
            self.at(self.w(1, "photon"), FadeIn(p))       # start an animation on a word
            self.span(self.e(2), p.animate.shift(UP))     # animate until the end of sentence 2
            self.outro()                                  # follow card until the end

Frame: 9 wide x 16 tall (1080 x 1920). The stage (where the animation lives) is roughly y in [-3.6, 5.2];
captions sit at the bottom, the question header at the top.
"""
from __future__ import annotations

import json
import math
import re
import os
import random
from pathlib import Path

import manimpango
import numpy as np
from manim import *  # noqa: F401,F403

ROOT = Path(__file__).resolve().parent.parent
for f in ("Montserrat-SemiBold.ttf", "Montserrat-Bold.ttf", "Montserrat-ExtraBold.ttf"):
    manimpango.register_font(str(ROOT / "assets" / "fonts" / "explainer" / f))

config.frame_height = 16
config.frame_width = 9
config.background_color = "#010206"

FAMILY = "Montserrat"
HEAD = "head"          # Montserrat ExtraBold: titles, chips, numbers
BODY = "body"          # Montserrat SemiBold: labels
CAPTION_WEIGHT = BOLD
_STYLE = {HEAD: ULTRABOLD, BODY: SEMIBOLD}


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def plain_text(s, weight=BOLD, color=WHITE):
    """One line of Montserrat with ligatures off, so there is exactly one glyph per non-space character
    (captions rely on this to colour single words inside a line)."""
    return MarkupText(f'<span font_features="liga=0,clig=0,dlig=0">{_esc(s)}</span>', font=FAMILY, weight=weight,
                      font_size=48, color=color)

# palette: deep space background, warm sunlight, cool electrons, one highlight
INK = "#EAF2FF"
DIM = "#7C8DB5"
ACCENT = "#FFD166"
CYAN = "#4CC9F0"
BLUE = "#4361EE"
VIOLET = "#7B5CFF"
PINK = "#F72585"
ORANGE = "#FF8C42"
RED = "#FF4D5E"
GREEN = "#2EC4B6"
SUN = "#FFB703"

STAGE_Y = 0.4        # middle of the animation area
CAPTION_Y = -5.9
# The channel name on the cover badge: `brand:` in funmathics.yaml (or the FUNMATHICS_BRAND environment variable).
import os as _os, re as _re
BRAND = (_os.environ.get("FUNMATHICS_BRAND") or next(iter(_re.findall(r'^brand:\s*"?([^"\n#]+?)"?\s*(?:#.*)?$',
         (Path(__file__).resolve().parent.parent / "funmathics.yaml").read_text(), _re.M)), "MY SCIENCE CHANNEL")).upper()
HEADER_Y = 6.27     # one-line header between y 5.85 and 6.7: YouTube's channel grid crops the 9:16 frame to
                    # about 2:3, cutting everything above y = 6.75, and the Shorts shelf shows a video frame


_REF = {}


def text(s, size=0.5, color=INK, font=BODY, weight=None):
    """Text whose capital letters are `size` scene units tall, whatever letters it contains.
    font is HEAD (ExtraBold) or BODY (SemiBold); weight overrides it."""
    w = weight or _STYLE.get(font, SEMIBOLD)
    if w not in _REF:
        _REF[w] = plain_text("H", w).height
    return plain_text(s, w, color).scale(size / _REF[w])


def label(s, size=0.36, color=INK):
    return text(s, size, color)


def chip(s, color=ACCENT, size=0.42, fill="#0B1230"):
    """A rounded pill with a key fact or an equation."""
    t = text(s, size, color, font=HEAD)
    if t.width > 7.6:                   # keep every pill inside the 9-unit frame
        t.scale(7.6 / t.width)
    box = RoundedRectangle(corner_radius=0.22, width=t.width + 0.7, height=t.height + 0.5)
    box.set_fill(fill, 0.92).set_stroke(color, 2.5, 0.9)
    return VGroup(box, t)


def glow(mob, color=None, layers=10, spread=0.5, opacity=0.5):
    """Soft glow behind any shape: stacked, widening, fading strokes."""
    color = color or mob.get_color()
    g = VGroup()
    for i in range(layers):
        k = (i + 1) / layers
        c = mob.copy().set_fill(opacity=0).set_stroke(color, width=2 + 60 * spread * k, opacity=opacity * (1 - k) ** 2 / 2)
        g.add(c)
    return g


def glow_dot(point=ORIGIN, color=CYAN, r=0.12, halo=4.0, opacity=0.6):
    """A glowing particle: bright core + soft halo of concentric discs."""
    halo_g = VGroup(*[Circle(radius=r * (1 + halo * k)).set_fill(color, opacity * 0.18 * (1 - k) ** 1.6).set_stroke(width=0)
                      for k in np.linspace(0.08, 1, 9)])
    core = Circle(radius=r).set_fill(interpolate_color(ManimColor(color), WHITE, 0.55), 1).set_stroke(color, 2)
    return VGroup(halo_g, core).move_to(point)


def set_alpha(mob, a):
    """Fade a layered mobject (glows, particles) without flattening its soft layers: every part keeps
    its own opacity, multiplied by a (0..1)."""
    a = max(0.0, min(1.0, a))
    for sm in mob.family_members_with_points():
        if not hasattr(sm, "_a0"):
            sm._a0 = (sm.get_fill_opacity(), sm.get_stroke_opacity())
        sm.set_fill(opacity=sm._a0[0] * a)
        sm.set_stroke(opacity=sm._a0[1] * a)
    return mob


def halo(point=ORIGIN, color=SUN, r=1.0, opacity=0.6, steps=10):
    """Only the soft glow, no core: for things that start glowing (heated metal, a lit bulb)."""
    return VGroup(*[Circle(radius=r * k).set_fill(color, opacity * 0.22 * (1 - k) ** 1.4 + 0.0).set_stroke(width=0)
                    for k in np.linspace(0.1, 1, steps)]).move_to(point)


def electron(point=ORIGIN, r=0.13):
    e = glow_dot(point, CYAN, r)
    e.add(text("−", r * 1.3, "#062033", HEAD).move_to(point))
    return e


def hole(point=ORIGIN, r=0.13):
    h = Circle(radius=r).set_stroke(ORANGE, 3).set_fill(ORANGE, 0.12).move_to(point)
    return VGroup(h, text("+", r * 1.2, ORANGE, HEAD).move_to(point))


def wave_path(start, end, color=ACCENT, cycles=4, amp=0.16, width=5):
    start, end = np.array(start, float), np.array(end, float)
    d = end - start
    L = np.linalg.norm(d)
    u = d / L
    n = np.array([-u[1], u[0], 0])
    f = lambda s: start + u * s * L + n * amp * math.sin(2 * math.pi * cycles * s)
    return ParametricFunction(f, t_range=[0, 1, 1 / 120], color=color, stroke_width=width)


def photon(start, end, color=ACCENT, length=1.0, cycles=3, amp=0.14):
    """A short glowing wave packet pointing from start toward end, placed at start."""
    start, end = np.array(start, float), np.array(end, float)
    u = (end - start) / np.linalg.norm(end - start)
    w = wave_path(start - u * length / 2, start + u * length / 2, color, cycles, amp, 6)
    taper = VGroup(glow(w, color, 5, 0.12, 0.8), w)
    return taper


def fly(mob, start, end, run_time=1.0, fade=True):
    """Animation: move a mobject from start to end, fading in at the start and out at the end."""
    start, end = np.array(start, dtype=float), np.array(end, dtype=float)
    mob.move_to(start)
    set_alpha(mob, 1)                   # remember each layer's own opacity
    edge = min(0.2, 0.12 / max(run_time, 0.01))

    def step(m, t):
        m.move_to(start + (end - start) * t)
        if fade:
            set_alpha(m, min(1.0, t / edge, (1 - t) / edge))
    return UpdateFromAlphaFunc(mob, step, run_time=run_time, rate_func=linear)


def sun(radius=1.0, point=ORIGIN):
    """A glowing sun with a gradient core and slowly turning rays (add_updater keeps them turning)."""
    halo = VGroup(*[Circle(radius=radius * (1 + 1.6 * k)).set_fill(SUN, 0.16 * (1 - k) ** 1.5).set_stroke(width=0)
                    for k in np.linspace(0.05, 1, 12)])
    core = Circle(radius=radius).set_fill(["#FFF3B0", SUN, ORANGE], 1).set_stroke(width=0)
    core.set_sheen_direction(DR)
    rays = VGroup(*[Line(ORIGIN, RIGHT * radius * 0.45).set_stroke(SUN, 5, 0.6).shift(RIGHT * radius * 1.2)
                    .rotate(a, about_point=ORIGIN) for a in np.arange(0, TAU, TAU / 16)])
    rays.add_updater(lambda m, dt: m.rotate(0.12 * dt, about_point=core.get_center()))
    return VGroup(halo, rays, core).move_to(point)


def planet(radius=1.0, colors=("#3A86FF", "#1B3A8A"), point=ORIGIN, light_from=LEFT, night=0.72):
    """A shaded planet: gradient body + night side on the far side from the light."""
    body = Circle(radius=radius).set_fill(list(colors), 1).set_stroke(width=0)
    body.set_sheen_direction(light_from)
    shade = shadow_half(radius, light_from, night)
    rim = Circle(radius=radius).set_stroke(interpolate_color(ManimColor(colors[0]), WHITE, 0.4), 2, 0.6)
    return VGroup(body, shade, rim).move_to(point)


def shadow_half(radius, light_from=LEFT, opacity=0.72):
    ang = angle_of_vector(np.array(light_from, float))
    s = Sector(radius=radius, angle=PI, start_angle=ang + PI / 2).set_fill("#02030A", opacity).set_stroke(width=0)
    return s


def spectrum(width=6.0, height=0.5):
    """Visible rainbow, violet (left) to red (right)."""
    cols = ["#7F00FF", "#3D5AFE", "#00B0FF", "#00E676", "#FFEA00", "#FF9100", "#FF1744"]
    r = Rectangle(width=width, height=height).set_fill(cols, 1).set_stroke(width=0)
    r.set_sheen_direction(RIGHT)
    return r


def nm_color(nm):
    """Approximate colour of light of a wavelength in nanometres (380-750)."""
    stops = [(380, "#7F00FF"), (440, "#3D5AFE"), (490, "#00B0FF"), (520, "#00E676"), (570, "#FFEA00"),
             (600, "#FF9100"), (650, "#FF1744"), (750, "#8B0000")]
    nm = min(max(nm, 380), 750)
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        if nm <= b:
            return interpolate_color(ManimColor(ca), ManimColor(cb), (nm - a) / (b - a))
    return ManimColor(stops[-1][1])


def temp_color(k):
    """Colour of a glowing black body at temperature k (kelvin), 1000-12000 K."""
    stops = [(1000, "#FF3800"), (2000, "#FF8912"), (3000, "#FFB46B"), (4000, "#FFD1A3"), (5500, "#FFF1E0"),
             (6500, "#FFFEFA"), (8000, "#E3E9FF"), (12000, "#B5C7FF")]
    k = min(max(k, 1000), 12000)
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        if k <= b:
            return interpolate_color(ManimColor(ca), ManimColor(cb), (k - a) / (b - a))
    return ManimColor(stops[-1][1])


COVER = os.environ.get("FM_COVER") == "1"     # render the Short's cover frame instead of the video


class _CoverDone(Exception):
    pass


def atom_badge(r=0.35):
    """The channel emblem, small: a nucleus and three neon orbits."""
    core = VGroup(halo(ORIGIN, SUN, 0.6 * r, 0.5, 8),
                  Circle(radius=0.22 * r).set_fill([ORANGE, RED], 1).set_stroke(width=0))
    orbits = VGroup()
    for k, (ang, c) in enumerate(((0, CYAN), (60, PINK), (120, ACCENT))):
        e = Ellipse(width=2 * r, height=0.72 * r).rotate(math.radians(ang)).set_stroke(c, 2.2, 0.95)
        orbits.add(e, glow_dot(e.point_from_proportion((0.3 + 0.37 * k) % 1), c, 0.07 * r, 2.5, 0.7))
    return VGroup(orbits, core)


class Explainer(Scene):
    """Base scene: background, captions synced to the narration, header, timing helpers, outro."""

    def setup(self):
        self.T = json.loads(Path(os.environ["FM_TIMING"]).read_text())
        self.beats = self.T["beats"]
        self.rng = random.Random(7)
        self._background()
        if COVER:
            self.captions = VGroup()
        else:
            self._captions()

    # ---------------------------------------------------------------- timing
    @property
    def now(self):
        return getattr(self, "_cover_t", None) or self.renderer.time

    def b(self, i):
        """Start of sentence i."""
        return self.beats[i]["t0"]

    def e(self, i):
        """End of sentence i."""
        return self.beats[i]["t1"]

    def w(self, i, word, n=1, end=False):
        """When `word` (its n-th time) is spoken in sentence i. Falls back to the sentence start."""
        key = word.lower().strip(".,!?")
        hits = [x for x in self.beats[i]["words"] if x[0].lower().strip(".,!?;:'\"") == key]
        if len(hits) < n:
            print(f"[kit] word {word!r} not found in sentence {i}; using its start")
            return self.b(i)
        return hits[n - 1][2 if end else 1]

    def until(self, t):
        dt = t - self.now
        if dt > 1 / config.frame_rate:
            self.wait(dt)

    def at(self, t, *anims, run_time=1.0, **kw):
        """Wait until time t, then play."""
        self.until(t)
        self.play(*anims, run_time=run_time, **kw)

    def span(self, t_end, *anims, minimum=0.4, **kw):
        """Play so the animation finishes at t_end."""
        self.play(*anims, run_time=max(minimum, t_end - self.now), **kw)

    # ---------------------------------------------------------------- look
    def _background(self):
        bg = Rectangle(width=9.2, height=16.2).set_fill(["#040818", "#01030A", "#000000"], 1).set_stroke(width=0)
        bg.set_sheen_direction(DOWN)
        blobs = VGroup()
        for (x, y, r, c, o) in [(-3.2, 4.5, 3.4, VIOLET, 0.04), (3.4, -1.0, 3.8, BLUE, 0.03), (-2.0, -6.0, 3.0, PINK, 0.02)]:
            for k in np.linspace(0.1, 1, 8):
                blobs.add(Circle(radius=r * k).set_fill(c, o * (1 - k) ** 1.2).set_stroke(width=0).move_to([x, y, 0]))
        stars = VGroup()
        for _ in range(170):
            r = self.rng.choice([0.012, 0.016, 0.022, 0.03])
            s = Dot([self.rng.uniform(-4.5, 4.5), self.rng.uniform(-8, 8), 0], radius=r, color=WHITE)
            s.set_opacity(self.rng.uniform(0.18, 0.75))
            s.phase = self.rng.uniform(0, TAU)
            s.base = s.get_fill_opacity()
            stars.add(s)
        twinkle = stars[:40]

        def tw(m, dt):
            t = self.now
            for s in m:
                s.set_opacity(s.base * (0.55 + 0.45 * math.sin(2.1 * t + s.phase)))
        twinkle.add_updater(tw)
        self.add(bg, blobs, stars)
        self.bg = VGroup(bg, blobs, stars)

    @staticmethod
    def _caption_words(beat):
        """The sentence as written (with its punctuation), each word carrying the spoken timing.
        Timings come one per [\\w']+ piece; a written word made of several pieces (e.g. "twenty-three")
        spans all of them, and pure punctuation sticks to the word before it."""
        timed = beat["words"]
        toks = beat["say"].split()
        if not timed:
            return [[t, beat["t0"], beat["t1"]] for t in toks]
        out, j = [], 0
        for tok in toks:
            n = len(re.findall(r"[\w']+", tok))
            if n == 0:
                if out:
                    out[-1][0] += tok
                continue
            if j + n > len(timed):           # timing ran out: fall back to the last known time
                s0 = e0 = timed[-1][2]
            else:
                s0, e0 = timed[j][1], timed[j + n - 1][2]
            out.append([tok, s0, e0])
            j += n
        if j != len(timed):
            print(f"[kit] caption words {j} != timed words {len(timed)}: {beat['say'][:40]!r}")
        return out

    @staticmethod
    def _sentences(words):
        """Split [[word, s, e], ...] into sentences at words ending in . ? or !"""
        out, cur = [], []
        for w in words:
            cur.append(w)
            if re.search(r"[.?!][\"')]*$", w[0]):
                out.append(cur)
                cur = []
        if cur:
            out.append(cur)
        return out

    LINE_MAX = 24        # characters per caption line
    PAGE_MAX = 44        # characters per caption page (two lines)

    @classmethod
    def _lines(cls, toks):
        """One page of words as one line, or two lines split as evenly as possible (a comma is a good break)."""
        text = " ".join(toks)
        if len(text) <= cls.LINE_MAX - 2 or len(toks) < 2:
            return [toks]
        best = None
        for i in range(1, len(toks)):
            a, b = " ".join(toks[:i]), " ".join(toks[i:])
            cost = max(len(a), len(b)) - (3 if toks[i - 1][-1] in ",;:" else 0)
            if best is None or cost < best[0]:
                best = (cost, i)
        return [toks[:best[1]], toks[best[1]:]]

    @classmethod
    def _pages(cls, sent):
        """Split one sentence into the fewest pages that fit, pages of similar length, preferring to break
        after a comma, and never leaving a single short word alone."""
        def size(ws):
            return len(" ".join(w[0] for w in ws))

        def fits(ws):
            return all(len(" ".join(l)) <= cls.LINE_MAX + 2 for l in cls._lines([w[0] for w in ws]))

        if size(sent) <= cls.PAGE_MAX and fits(sent):
            return [sent]
        n = math.ceil(size(sent) / cls.PAGE_MAX)
        target = size(sent) / n
        best = None
        for i in range(2, len(sent) - 1):                 # at least two words on each side
            head, tail = sent[:i], sent[i:]
            if not fits(head):
                break
            cost = abs(size(head) - target) - (8 if sent[i - 1][0][-1] in ",;:" else 0)
            if best is None or cost < best[0]:
                best = (cost, i)
        if best is None:
            return [sent]
        return [sent[:best[1]]] + cls._pages(sent[best[1]:])

    def _wrap(self, words, max_chars=22):
        lines, cur = [], []
        for w in words:
            if cur and len(" ".join(cur + [w])) > max_chars:
                lines.append(cur)
                cur = []
            cur.append(w)
        if cur:
            lines.append(cur)
        return lines

    def _captions(self):
        """Karaoke captions: the current sentence, each word lighting up as it is spoken."""
        self.cap_groups = []
        self._cap_ref = plain_text("H", CAPTION_WEIGHT).height
        for bi, beat in enumerate(self.beats):
            words = self._caption_words(beat)
            nxt = self.beats[bi + 1]["t0"] if bi + 1 < len(self.beats) else beat["t1"] + 1.0
            end = min(nxt - 0.08, beat["t1"] + 0.9)
            pages = []
            for whole in self._sentences(words):          # a page never holds two sentences
                for sent in self._pages(whole):           # balanced pages, breaking after commas if possible
                    rows, items, k = VGroup(), [], 0
                    for ln in self._lines([x[0] for x in sent]):   # one or two lines
                        # the whole line is one text, so every word shares the same baseline; each word is
                        # then the slice of glyphs that belongs to it
                        row = plain_text(" ".join(ln), CAPTION_WEIGHT).scale(0.42 / self._cap_ref)
                        row.set_stroke("#000000", 7, 0.6, background=True)
                        g = 0
                        for wtxt in ln:
                            n = len(wtxt.replace(" ", ""))
                            items.append((VGroup(*row.submobjects[g:g + n]), sent[k][1], sent[k][2]))
                            g += n
                            k += 1
                        if g != len(row.submobjects):
                            print(f"[kit] caption glyphs {len(row.submobjects)} != characters {g}: {' '.join(ln)!r}")
                        rows.add(row)
                    rows.arrange(DOWN, buff=0.24).move_to([0, CAPTION_Y, 0])
                    pages.append([rows, items])
            for pi, (rows, items) in enumerate(pages):
                a = beat["t0"] - 0.12 if pi == 0 else items[0][1] - 0.08
                b = pages[pi + 1][1][0][1] - 0.08 if pi + 1 < len(pages) else end
                self.cap_groups.append((rows, items, a, b))
        holder = VGroup(*[g[0] for g in self.cap_groups])
        for g in holder:
            g.set_opacity(0)
        accent = ManimColor(ACCENT)

        def upd(m, dt):
            t = self.now
            for rows, items, a, b in self.cap_groups:
                if not (a <= t <= b) or getattr(self, "captions_off", False):
                    rows.set_opacity(0)
                    continue
                fade = min(1, (t - a) / 0.15, (b - t) / 0.15)
                pop = 1 - (1 - min(1, (t - a) / 0.25)) ** 3
                for wt, s, e in items:
                    if t < s:
                        wt.set_fill(WHITE, 0.38 * fade).set_stroke(opacity=0.25 * fade, background=True)
                    elif t <= e + 0.05:
                        wt.set_fill(accent, fade).set_stroke(opacity=0.55 * fade, background=True)
                    else:
                        wt.set_fill(WHITE, fade).set_stroke(opacity=0.55 * fade, background=True)
                rows.move_to([0, CAPTION_Y - 0.18 * (1 - pop), 0])
        holder.add_updater(upd)
        holder.set_z_index(20)          # captions always draw above the animation
        self.add(holder)
        self.captions = holder

    def header(self, s=None, size=0.32):
        """The question, small, on one line near the top, kept below the strip YouTube's grid crops off."""
        s = s or self.T["title"]
        t = text(s, size, INK, HEAD)
        t.scale(min(1, 8.1 / t.width))          # long titles shrink to fit one line, nearly the full width
        bar = RoundedRectangle(corner_radius=0.3, width=max(t.width + 0.6, 5), height=t.height + 0.36)
        bar.set_fill("#0B1230", 0.85).set_stroke(ACCENT, 2, 0.6)
        bar.set_z_index(5)
        t.set_z_index(6)
        return VGroup(bar, t).move_to([0, HEADER_Y, 0])

    def hook(self, s=None, until=None, art=None):
        """Big question in the middle during sentence 0, then it slides up to become the header.
        art: an optional small illustration of the topic, shown under the question (centred at y = -2.4)
        and faded out with it."""
        s = s or self.T["title"]
        if COVER:
            self._cover(s, art)
        lines = self._wrap(s.split(), 16)
        big = VGroup(*[text(" ".join(l), 0.62, INK, HEAD) for l in lines]).arrange(DOWN, buff=0.3)
        big.scale(min(1, 8.0 / big.width))      # a 16-character line of wide letters can exceed the frame
        qmark = text("?", 3.2, ACCENT, HEAD).set_opacity(0.12).move_to([2.6, STAGE_Y + 1.2, 0])
        big.move_to([0, STAGE_Y + 0.8, 0])
        extra = []
        if art is not None:
            art.move_to([0, -2.4, 0])
            extra = [FadeIn(art, shift=UP * 0.3, scale=0.85)]
        self.play(LaggedStart(*[FadeIn(l, shift=UP * 0.3, scale=0.92) for l in big], lag_ratio=0.25),
                  FadeIn(qmark, scale=1.4), *extra, run_time=1.0)
        self.until(until if until is not None else self.e(0) - 0.2)
        hdr = self.header(s)
        self.play(FadeOut(big, shift=UP * 1.2, scale=0.6), FadeIn(hdr, shift=UP * 0.6), FadeOut(qmark),
                  *([FadeOut(art, scale=0.8)] if art is not None else []), run_time=0.7)
        if art is not None:
            art.clear_updaters()
            self.remove(art)
        self.head = hdr
        return hdr

    def clear_stage(self, run_time=0.6, keep=()):
        """Fade out everything except the background, captions, header and `keep`."""
        keep_ids = {id(m) for m in (self.bg, self.captions, getattr(self, "head", None), *keep) if m is not None}
        gone = [m for m in self.mobjects if id(m) not in keep_ids]
        if gone:
            self.play(*[FadeOut(m) for m in gone], run_time=run_time)

    def outro(self, line="math & physics you can see"):
        """Clear the stage and show the follow card until the very end."""
        self.until(max(self.now, self.e(len(self.beats) - 1) - 1.2))
        self.clear_stage(keep=())
        title = text("FOLLOW FOR MORE", 0.62, ACCENT, HEAD)
        title.scale(min(1, 7.6 / title.width)).move_to([0, 2.2, 0])
        sub = text(line, 0.34, INK).next_to(title, DOWN, buff=0.35)
        btn = RoundedRectangle(corner_radius=0.45, width=4.4, height=0.95).set_fill("#FF3B6B", 1).set_stroke(width=0)
        btn_t = text("FOLLOW", 0.34, WHITE, HEAD)
        button = VGroup(glow(btn, "#FF3B6B", 8, 0.3, 0.6), btn, btn_t).move_to([0, 0.2, 0])
        cursor = Triangle().scale(0.22).rotate(PI / 7).set_fill(WHITE, 1).set_stroke("#000", 2).move_to([1.6, -0.9, 0])
        self.play(FadeIn(title, shift=DOWN * 0.3), FadeIn(sub), GrowFromCenter(button), run_time=0.8)
        self.play(cursor.animate.move_to(button.get_center() + RIGHT * 0.4 + DOWN * 0.2), run_time=0.6)
        self.play(button.animate.scale(0.9), run_time=0.12)
        done = text("FOLLOWING ✓", 0.3, WHITE, HEAD)
        done.scale(min(1, 3.8 / done.width)).move_to(btn_t)
        self.play(button.animate.scale(1 / 0.9), btn.animate.set_fill(GREEN), Transform(btn_t, done),
                  Flash(button.get_center(), color=ACCENT, line_length=0.4, num_lines=14, flash_radius=1.9), run_time=0.5)
        self.until(self.T["duration"] - 0.05)

    def _cover(self, s, art):
        """The Short's cover: the question big at the top, the topic's illustration enlarged under it, the
        channel badge; kept clear of the strips the Shorts player covers (bottom ~25%, right edge)."""
        drawn = [m for m in self.mobjects if m is not self.bg and m is not getattr(self, "captions", None)]
        for m in drawn:                          # cleared, then re-added below as the art if there is no art=
            self.remove(m)
        picture = [m for m in drawn if m.width < 0.8 * config.frame_width and m.height < 0.6 * config.frame_height]
        if art is None and picture:              # scenes that draw their opening picture before hook();
            art = VGroup(*picture)               # full-frame backdrops (starfields) are left out
        lines = self._wrap(s.split(), 13)
        big = VGroup(*[text(" ".join(l), 0.9, INK, HEAD) for l in lines]).arrange(DOWN, buff=0.34)
        # Keep the title inside the middle 75% of the height (y within +-6 of 16): YouTube's channel grid and
        # shelves crop covers to about 2:3, and some surfaces tighter, so the top 12.5% is not safe.
        big.scale(min(1, 7.8 / big.width, 3.8 / big.height)).move_to([0, 4.3, 0])
        if big.get_top()[1] > 5.7:
            big.shift(DOWN * (big.get_top()[1] - 5.7))
        bar = RoundedRectangle(corner_radius=0.06, width=min(big.width, 3.2), height=0.12)
        bar.set_fill(ACCENT, 1).set_stroke(width=0).next_to(big, DOWN, buff=0.38)
        qmark = text("?", 5.5, ACCENT, HEAD).set_opacity(0.10).move_to([2.6, 3.4, 0])
        self.add(qmark, big, bar)
        if art is not None:
            # a still: show the art as it looks at the end of the opening (updaters that heat, spin or
            # light it up read self.now), then freeze it
            self._cover_t = max(0.5, self.e(0) - 0.3)
            art.update(0)
            for m in art.get_family():
                m.clear_updaters()
            top, bottom = bar.get_bottom()[1] - 0.6, -4.0
            art.scale(min(3.0, 7.4 / max(art.width, 1e-3), (top - bottom) / max(art.height, 1e-3)))
            art.move_to([0, (top + bottom) / 2, 0])
            self.add(art)
        badge = VGroup(atom_badge(0.42), text(BRAND, 0.3, INK, HEAD)).arrange(RIGHT, buff=0.3)
        pill = RoundedRectangle(corner_radius=0.45, width=badge.width + 0.8, height=0.95)
        pill.set_fill("#0B1230", 0.85).set_stroke(ACCENT, 2, 0.5)
        self.add(VGroup(pill, badge.move_to(pill)).move_to([0, -5.05, 0]))
        raise _CoverDone

    def construct(self):
        if COVER:
            try:
                self.build()
            except _CoverDone:
                return
            print("[kit] no hook() in this scene: cover is its last frame")
            return
        self.build()
        if self.now < self.T["duration"] - 0.1:
            self.until(self.T["duration"])

    def build(self):
        raise NotImplementedError
