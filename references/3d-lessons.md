# 3D lessons (Blender)

One lesson is one YAML file in `lessons/`, and one Short. Blender (headless Eevee) builds a 3D world; the
narration's word timestamps sync every action to the spoken word. Study the bundled examples first:
`lessons/volume-of-a-cube.yaml` (kids, sunny meadow) and `lessons/volume-of-a-cube-teen.yaml` (teens, space theme).

## Themes and narrators

| theme | look | music | default narrator |
|---|---|---|---|
| `meadow` | sunny cartoon meadow (default) | happy ukulele and glockenspiel | `af_heart` (warm female) |
| `night` | moonlit, stars, fireflies, calmer | lo-fi, minor key | `am_michael` (calm male) |
| `mystic` | twilight, glowing crystals, sparkles | dreamy harp and pads | `bf_emma` (British storyteller) |
| `candy` | candy land, lollipops, gumdrops | bouncy, brighter | `af_kore` |
| `space` | moon surface, ringed planet, neon; for teens and adults | dark synthwave | `qwen:aiden` (needs the optional Qwen model) |

Any lesson renders in any theme: `uv run funmathics render lessons/<id>.yaml --theme night`.
Set `audience: kids` or `audience: teens` (teens get a sleeker font and no cartoon sounds).

## The lesson file

```yaml
id: volume-of-a-cube            # output file name (out/<id>.mp4)
title: How do you calculate the volume of a cube?
description: ...                # copied to out/<id>.json for uploading
tags: [math for kids, volume]
voice: af_heart                 # Kokoro voice
speed: 0.92                     # narration speed
tts: kokoro                     # or "say" to use the macOS voice (voice: Samantha)
music: {seed: 3, bpm: 104}      # seed picks the progression/melody (or a track in assets/music)
scene:
  world: meadow
  grid: [3, 3, 3]               # cube size in blocks for glass_box / blocks / edge
beats:
  - say: How do you calculate the volume of a cube?     # one spoken sentence
    caption: optional big on-screen text for this beat
    pause: 0.5                                          # optional extra hold (s)
    show:                                               # what happens on screen
      - hud: {text: "...", style: question}
```

## Rules for kids' Shorts

1. **The first beat asks the question**, shown with `style: question`. It is
   already on screen in frame 0, which is your hook and auto-thumbnail.
2. **The last beat is the follow ask**, with `follow_me: {}`.
3. Keep sentences short (about 3 to 10 words). Use one idea per beat and a
   total of 30 to 45 seconds.
4. Captions should be 2 to 5 words. Wrap key words in `*stars*` to turn them
   **yellow**.
5. Say numbers as words ("twenty seven") so you can sync to them with `@twenty`.

## Timing: `at` and `dur`

Every action takes an optional `at`, which defaults to the start of the sentence:

| `at` value         | meaning                                             |
|--------------------|-----------------------------------------------------|
| `1.2`              | 1.2 s after the sentence starts                     |
| `"@nine"`          | when the word "nine" starts being spoken            |
| `"@three#2"`       | the 2nd "three" in the sentence                     |
| `"@tall:end"`      | when "tall" finishes                                |
| `"@seven+0.3"`     | 0.3 s after "seven" starts                          |

Word times come from Kokoro itself, so they stay correct when you change the
voice or speed. `dur` sets how long a spread-out action (such as `blocks`)
takes. By default it uses the rest of the sentence.

## Actions

| verb        | params | what it does |
|-------------|--------|--------------|
| `hud`       | `text`, `style` (`question` / `caption` / `big` / `equation` / `small`), `beats` (how many beats it stays, default 1) | Big outlined screen text. A new text of the same style replaces the old one. `\n` forces a line break. |
| `glass_box` | `opacity`, `color`, `size` | First use drops a solid box in with a thud. Later uses fade it to the new opacity, and a white frame appears once it is see-through. |
| `blocks`    | `x: [from, to]`, `y`, `z` (half-open cell ranges), `color`, `order` (`xyz`) | Toy blocks pop in one by one, each with a musical pop. They are coloured by layer unless you set `color`. |
| `edge`      | `axis` (`x` length, `y` width, `z` height), `label`, `color` | A measuring line grows along that side, with a floating label. |
| `flash`     | `z` | A layer of blocks pulses, with a chime. |
| `camera`    | `preset` (`swoop`, `wide`, `close`, `high`, `front`, `top`, `orbit`), `move` (seconds) | Smooth camera move. `swoop` is the opening fly-in. |
| `confetti`  |  | Confetti, a sparkle and a ta-da. |
| `sfx`       | `name` (`pop`, `pop_big`, `whoosh`, `swish`, `ding`, `chime`, `boing`, `thud`, `sparkle`, `tada`, `click`, `blip`), `pitch` | Plays one sound effect. |
| `clear`     | `what: [hud, edges, blocks, box]` | Removes things from the screen. |
| `follow_me` | `text`, `sub` | The end card: FOLLOW ME!, a red button that gets tapped and turns into FOLLOWING!, and the blocks dance. |

Sound effects are added automatically for most actions. Use `sfx` for extras.

## Adding new visuals

The vocabulary above covers block- and box-based lessons (volume, area,
multiplication arrays, counting, place value). For other topics (fractions,
shapes, angles, clocks), add a verb in two places:

1. `funmathics/choreo.py`: turn the action into timed cues, plus any sound effects.
2. `blender/render_lesson.py`: build the objects for that cue type in the
   "build cues" section, and animate them in `update(t)`.

Animation is computed per frame from time `t`, with no keyframes, so any single
frame can be rendered with `funmathics stills`.

## Beyond blocks: free-form 3D visuals

Pick the picture that fits the idea instead of always building with blocks. Shapes, charts, curves, surfaces
and dots are placed in world units around the stage (`scene: {frame: [width, height]}` frames the camera). The
full list is in the docstring of `funmathics/visuals.py`.

```yaml
- shape: {id: cyl, kind: cylinder, size: [1.5, 1.5, 2.2], opacity: 0.25, liquid: {color: water, level: 0}}
- fill: {id: cyl, level: 0.333, dur: 1.6}                       # pour water in
- bars: {id: ways, values: [1, 6, 15, 20, 15, 6, 1], height: 3}   # 3D bar chart
- curve: {id: wave, xyz: ["-0.4 + 0.19*t", "0", "1.6 + 0.6*sin(t)"], t: [0, 12.566]}
- surface: {id: dish, fn: "min((x*x + y*y)/4, 1)", x: [-2, 2], y: [-2, 2]}
- dots: {id: darts, count: 300, box: [[-1.5, 1.5], [-1.5, 1.5], [0.1, 0.1]], rule: "x*x + y*y < 2.25"}
```

## Narrators

Set `voice:` to choose the engine: a Kokoro voice (`af_heart`, `bm_george`, `bf_emma`, ...; installed by
setup), `pocket:<voice>` (Kyutai Pocket TTS: `eve`, `michael`, `caro_davy`, ...), `qwen:aiden` / `qwen:ryan`
(Qwen3-TTS, a 4.5 GB optional download), or `chatterbox:default`.

## Check it (required)

```bash
uv run funmathics check lessons/<id>.yaml              # validates against what the renderer can draw
uv run funmathics stills lessons/<id>.yaml             # PNGs: the middle of every beat plus the follow tap
uv run funmathics render lessons/<id>.yaml --preview   # half-resolution draft video
uv run funmathics render lessons/<id>.yaml             # full render -> out/<id>.mp4 and out/<id>.json
```

Look at every still: text readable and not overlapping, blocks and labels in view, the question on screen in
the first frame. A full render takes about 0.3 s per frame (about 5 minutes for a 35-second Short on an
M-series Mac).
