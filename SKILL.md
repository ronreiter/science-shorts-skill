---
name: science-explainer-shorts
description: Make narrated, animated vertical (9:16) science and math explainer Shorts for YouTube Shorts, TikTok and Reels with the bundled FunMathics engine - 2D explainers (Manim, glowing space-style diagrams timed to the narration) and 3D lessons (Blender toy-block worlds). Use when asked to make, write, script, animate, preview, fix or batch-render an explainer video, a "science short", a "why does..." / "what if..." / "how does..." video, or a kids' math Short, or to set up this engine on a Mac.
---

# Science explainer Shorts (2D and 3D)

This skill makes 40–60 second vertical videos that answer **one question** from the basics: a question hook,
9–11 spoken sentences, animation synced to the words, captions, music, and a "Follow for more" end card.
Everything runs locally on a Mac: narration is a local text-to-speech model, music and sound effects are
synthesized in code (royalty-free), and the pictures are drawn by code.

| Format | Files per video | Renderer | Best for |
|---|---|---|---|
| **2D explainer** (main format) | `explainers/<id>.yaml` (script) + `explainers/<id>.py` (Manim scene) | Manim | Physics, space, Earth, the body, "what if" — anything you can draw as a diagram |
| **3D lesson** | `lessons/<id>.yaml` only | Blender (Eevee) | Kids' and teens' math with blocks, boxes and measuring lines (volume, area, arrays, counting) |

The engine is in `engine/` next to this file. Read the reference for the format before writing:
- 2D: [references/2d-explainers.md](references/2d-explainers.md)
- 3D: [references/3d-lessons.md](references/3d-lessons.md)

## First-time setup (once per Mac)

1. Copy the engine somewhere to work in, e.g. `cp -R engine ~/science-shorts && cd ~/science-shorts`.
   (Work in the copy: renders write `out/`, `docs/videos/` and caches next to the code.)
2. Run `./scripts/setup_mac.sh`. It needs Homebrew; it installs ffmpeg, Blender and uv, then downloads the
   voice models once (a few hundred MB; the first run takes a while).
3. Set `brand:` in `funmathics.yaml` to the channel's name. It appears on every 2D cover badge.
4. Smoke test: `uv run funmathics explain explainers/why-is-the-sky-blue-2d.yaml --preview --no-send`
   should end with `done in …` and write `out/why-is-the-sky-blue-2d-preview.mp4`.

Apple Silicon is recommended. A 2D preview takes 1–4 minutes; a full 1080×1920 render about 3 minutes.

## Workflow for every video

1. **Pick one question** a curious teen would ask. Decide the single idea the video must get across, and the
   facts to verify. If a fact is uncertain or changes over time, hedge it ("about", "as of 2025") or drop it.
2. **Write the script** (YAML) with `ready: false`, following the format's reference.
3. **Write the animation**: the `.py` scene for 2D, or the `show:` actions for 3D.
4. **Preview and look at it** (required, never skip):
   - 2D: `uv run funmathics explain explainers/<id>.yaml --preview --no-send 2>&1 | grep -E "\[kit\]|Error|Traceback|done in"`
   - 3D: `uv run funmathics stills lessons/<id>.yaml` (one PNG per beat), then `uv run funmathics render lessons/<id>.yaml --preview`
   - Make a contact sheet and view it:
     `ffmpeg -v error -y -i out/<id>-preview.mp4 -vf "fps=1/2.5,scale=180:-1,tile=8x3" -frames:v 1 /tmp/<id>.png`
5. **Fix and re-preview** until: it renders, there are no `[kit]` warnings, nothing overlaps the captions or
   the title, nothing leaves the frame, and every sentence has a clear, moving picture.
6. **Clean up** the preview files (`out/<id>-preview.*`, `out/.work/<id>-preview`) and set `ready: true`.
7. **Full render**: `uv run funmathics explain explainers/<id>.yaml --no-send` for one 2D video, or
   `uv run funmathics explain-batch --jobs 4` for every ready 2D script not rendered yet (set
   `--jobs` to about half the Mac's cores). 3D: `uv run funmathics render lessons/<id>.yaml`.
   Output: `out/<id>.mp4` plus `out/<id>.json` (title, description, tags for uploading).
8. **Covers**: `uv run funmathics covers` renders `out/<id>-cover.jpg` for every fully rendered 2D video (or
   pass script paths, e.g. `uv run funmathics covers explainers/<id>.yaml`): the opening question and its
   illustration, with the title inside the safe zone and the `brand:` badge.

## Rules that make these videos work

- **Hook first**: sentence 1 is the question, under 12 words, concrete and curious. The title (≤ 40 characters)
  is on screen from the first frame, so a paused frame explains the video.
- **Title must survive cropping**: YouTube's Shorts shelf and channel grid show a *frame from the video*, cropped
  to about 2:3, not the custom cover. Everything above y ≈ 6.75 (2D units) is cut. The kit's one-line header
  at y 6.27 is safe; never move it up or draw important things above y 5.8.
- **One idea per sentence**, spoken English, short words; numbers written the way they are said.
- **Something moves all the time**, and every sentence changes the picture on its key word.
- **Last sentence** is a one-line takeaway ending "Follow for more.", over the end card.
- **Accuracy**: explain the real mechanism; round honestly; debunk myths instead of repeating them; present open
  questions as open. When unsure, leave it out.
- **Safety**: no weapons design or construction details (physics, history and scale only); no medical advice;
  nothing harmful if imitated (risky things are framed as warnings, never as how-to); respectful about
  disasters (what happened physically, no graphic images).
- **Honesty with viewers**: the narration is a synthetic voice and scripts may be AI-drafted; say so in the
  channel's About text, and tick the platforms' "altered or synthetic content" boxes where they ask.
- **Don't edit `explainers/kit.py` to fix one video**: it is shared by every video, and changing it makes every
  rendered video out of date. Put one-off helpers at the top of that video's `.py`.

## Commands at a glance

```bash
uv run funmathics explain explainers/<id>.yaml --preview --no-send   # 2D draft (540x960, 15 fps)
uv run funmathics explain explainers/<id>.yaml --no-send             # 2D full render
uv run funmathics explain-batch --jobs 4                             # all ready 2D scripts not rendered yet
uv run funmathics covers [explainers/<id>.yaml ...]                  # 2D cover stills
uv run funmathics check lessons/<id>.yaml                            # validate a 3D lesson
uv run funmathics stills lessons/<id>.yaml [seconds ...]             # 3D: PNGs (default: mid-beat + end card)
uv run funmathics render lessons/<id>.yaml [--preview] [--theme meadow|night|mystic|candy|space]
uv run funmathics --help                                             # everything else
```

`--no-send` skips WhatsApp notifications (they are off in `funmathics.yaml` anyway). Uploading
(`upload-short`, `upload-all`) is optional and needs the person's own platform accounts and API credentials;
never set that up or upload anything unless the person explicitly asks, and never ask them to paste keys or
tokens into the chat.
