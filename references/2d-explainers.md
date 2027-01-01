# 2D explainers (Manim)

A video is two files with the same id: `explainers/<id>.yaml` (the script) and `explainers/<id>.py` (the
animation, a Manim scene built on `explainers/kit.py`). Ids are lowercase-with-dashes and end in `-2d`, e.g.
`how-a-fusion-reactor-works-2d`. Before writing your first one, study both bundled examples:
`why-is-the-sky-blue-2d` and `black-body-radiation-2d` (the `.yaml` and the `.py`). Match their quality.

## The script (`<id>.yaml`)

```yaml
id: how-a-fusion-reactor-works-2d
title: How does a fusion reactor work?        # the question on screen: 40 characters at most
description: One or two plain sentences for the video description.   # quote it if it contains ": "
tags: [physics, fusion, plasma, tokamak, science shorts]
voice: pocket:eve                              # the narrator (local Kyutai Pocket TTS)
music: {style: ambient, bpm: 60, seed: 123}    # a different seed for every video
ready: false                                   # true only after the preview passes
beats:
  - say: How do you build a star inside a machine?
  - say: ...
    sfx: [{name: whoosh, at: "@plasma"}]       # optional. names: pop pop_big whoosh swish ding chime boing
                                               # thud sparkle tada click blip. at: "@word" or "@word+0.3"
  - say: A star in a box. Follow for more.
```

- **First beat is the question**: the hook, under 12 words.
- **Last beat**: a one-line takeaway, ending "Follow for more."
- **9–11 beats, 40–60 seconds** (about 3 spoken words a second: 120–170 words).
- **One idea per beat**, one or two short sentences. Spoken English: no parentheses, abbreviations or symbols
  (write "degrees", "kilometers", "E equals m c squared", "ten to the thirty").
- **Accurate**: the real mechanism, honest rounding, no myths. Hedge recent or changing facts, or leave them out.
- **Tone**: calm, confident, wonder-filled. No "guys", no "smash that like".
- **Quote YAML values containing a colon and a space**, or the file won't load.

## The animation (`<id>.py`)

```python
"""One-paragraph summary of what the video shows."""
from kit import *  # noqa: F401,F403

class Video(Explainer):
    def build(self):
        art = VGroup(...)                  # a small picture of the topic, built but NOT added yet
        self.hook(art=art)                 # sentence 0: the big question + that picture (also the cover)
        ...                                # one section per sentence, synced to the narration
        self.outro()                       # last sentence: the follow card
```

**Frame**: 9 wide by 16 tall, origin at the centre. The question header is one line at y 6.27 (kept below the
strip that YouTube's grid crops off), and captions are at y -5.9. Keep your drawings between y -4.6 and 5.6
and x -4.2 and 4.2.

**Cover**: always pass the opening illustration to `self.hook(art=...)` and don't add your own picture before
calling it. `funmathics covers` builds each cover from this opening.

**Timing helpers** (seconds on the narration clock):
- `self.b(i)` / `self.e(i)`: start and end of sentence i (0-based).
- `self.w(i, "word")`: when that word is spoken in sentence i (`n=2` for its second time, `end=True` for when it
  ends). The word must be in that sentence's `say`, or the render prints `[kit] word ... not found`: fix every one.
- `self.at(t, *anims, run_time=...)`: wait until t, then play. `self.until(t)`: wait. `self.span(t_end, *anims)`:
  play so it ends at t_end.
- `self.now`: the current time, for updaters that move continuously.
- `self.clear_stage(keep=(...))`: fade out everything except the background, captions and header.

**Look helpers** (see `kit.py`): `text`, `label`, `chip`, `glow`, `glow_dot`, `halo`, `set_alpha`, `electron`,
`hole`, `wave_path`, `photon`, `fly`, `sun`, `planet`, `shadow_half`, `spectrum`, `nm_color`, `temp_color`.
Colours: `INK DIM ACCENT CYAN BLUE VIOLET PINK ORANGE RED GREEN SUN`.

**What good looks like**
- Something moves all the time (updaters, orbits, particles, waves). No static slides.
- Every sentence changes the picture, timed to its key words. Clear the previous section before the next one.
- Few words on screen, because the captions carry the narration: short labels and chips only.
- Glow and colour on the dark background; big, readable shapes; nothing off-screen or over the captions or header.

## Check it (required)

```bash
uv run funmathics explain explainers/<id>.yaml --preview --no-send 2>&1 | grep -E "\[kit\]|Error|Traceback|done in"
ffmpeg -v error -y -i out/<id>-preview.mp4 -vf "fps=1/2.5,scale=180:-1,tile=8x3" -frames:v 1 /tmp/<id>.png
```

Look at the contact sheet image. Fix and re-preview until it renders, there are no `[kit]` warnings, nothing
overlaps or leaves the frame, and every section has a clear picture. Then delete `out/<id>-preview.mp4`,
`out/<id>-preview.json` and `out/.work/<id>-preview`, and set `ready: true`. If you edit a ready video, set it
back to `ready: false` and preview again.

Run previews one at a time in the foreground. If a preview stops making progress for several minutes, stop only
that preview and fix the scene (see the `ImageMobject` pitfall below).

## Known pitfalls (found while making about 570 of these)

- **`ImageMobject`**: never fade one in or out, and never pass one to `hook(art=...)`. Manim 0.19.2 crashes with
  "Invalid mode for data type" and the render then hangs instead of exiting. Draw pictures from vector shapes.
- **`hook(art=...)`** moves the art to (0, -2.4) once with `move_to`. `always_redraw` art ignores that: draw it
  relative to an anchor Dot inside the art group, or at (0, -2.4) inside the redraw function. Only updaters on
  the art's top-level group are cleared afterwards.
- **A group whose parts you fade in one by one** never joins the scene itself, so its updater never runs:
  `self.add(group)` afterwards.
- **`set_opacity` on `glow()`, `halo()` or `glow_dot()`** flattens the soft layers into a solid (sometimes red)
  disc. Fade them with `set_alpha` in an `UpdateFromAlphaFunc`, or with the animation itself.
- **`FadeIn` on an `always_redraw` object** leaves a ghost copy, and an updater that sets opacity every frame
  cancels `FadeIn`.
- **`self.bring_to_back(self.bg)`** hides things behind the starfield (`self.bg` is a wrapper group). Add
  backdrops before other shapes instead.
- Don't name an attribute `fade` (it overrides `Mobject.fade`). Don't keep a reference to the scene on a mobject
  (copying crashes with "cannot pickle '_thread.lock'"; read the clock through a lambda). `.animate` on a plain
  Python attribute does nothing: use a `ValueTracker`.
- Very short `Arrow`s render as dashes: pass `max_stroke_width_to_length_ratio` and `max_tip_length_to_length_ratio`.
- `self.play()` with no animations raises an error. `Transform` from a `DashedVMobject` to a `Circle` can crash:
  use FadeOut plus Create.
- The Montserrat font has no emoji or symbols such as ❄: draw them.
- A contact-sheet frame that looks empty is often a crossfade between sections: keep crossfades short.
- Don't edit `kit.py` for one video. Put helpers you need at the top of your own `.py`.
