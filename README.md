# science-explainer-shorts

A Claude skill for making narrated, animated vertical science and math Shorts on a Mac:
**2D explainers** (Manim) and **3D lessons** (Blender), with local narration, code-synthesized music, captions
and a follow card. The engine it drives is bundled in `engine/`.

## Install

**Claude Code** (recommended; it needs a terminal to render):
```bash
git clone https://github.com/ronreiter/science-shorts-skill.git ~/.claude/skills/science-explainer-shorts
```
Then ask Claude: *"Set up the science explainer engine"*, and after that: *"Make a 2D explainer: why is the sky blue?"*

**Claude apps** (claude.ai or Desktop): download this repo as a ZIP and upload it in Settings → Capabilities →
Skills. Rendering still needs a Mac with a terminal, so Claude Code is the better fit.

## What's inside

- `SKILL.md`: the workflow and rules Claude follows
- `references/2d-explainers.md`, `references/3d-lessons.md`: the formats, helpers, checks and known pitfalls
- `engine/`: the renderer (Python), two example videos of each kind, and `scripts/setup_mac.sh`

Set `brand:` in `engine/funmathics.yaml` (in your working copy) to your channel's name.
