"""Visual + audio themes. Any lesson can be rendered in any theme:

  uv run funmathics render lessons/volume-of-a-cube.yaml --theme night

A theme sets the 3D world, colours, text style, music style and narrator.
`colors` remaps the named colours lessons use (orange, purple, teal, red,
blue, green, ...) so lessons stay theme-agnostic.
"""
from __future__ import annotations

from copy import deepcopy

THEMES: dict[str, dict] = {
    # Bright, happy, sunny meadow (the default).
    "meadow": {
        "world": "meadow",
        "sky": ["#DFF3FF", "#5DB2FF"], "sky_strength": 0.9,
        "sun": {"color": [1.0, 0.96, 0.9], "energy": 3.2, "angle": 6},
        "ground": ["#58B83C", "#86DB5E"], "stage": "#F6C67E",
        "hills": ["#4FAE3A", "#5CC044", "#45A035", "#69C94F"],
        "leaves": ["#2FA84F", "#3DBE5A", "#27944A"], "trunk": "#8B5A2B",
        "text": {"fill": "#FFFFFF", "accent": "#FFD60A", "outline": "#1B1035"},
        "block_emission": 0.0,
        "colors": {},
        "music": {"style": "happy", "bpm": 104},
        "voice": "af_heart", "speed": 0.92, "sfx_level": 1.0,
    },
    # Dark, calm, moonlit night: lo-fi minor-key music, calm male narrator.
    "night": {
        "world": "night",
        "sky": ["#2B3A6B", "#060A1C"], "sky_strength": 0.75,
        "sun": {"color": [0.72, 0.82, 1.0], "energy": 2.0, "angle": 3},
        "ground": ["#1B3326", "#25432F"], "stage": "#40465F",
        "hills": ["#13241B", "#182C21", "#101E17", "#1C3226"],
        "leaves": ["#163524", "#1B3F2B", "#12301F"], "trunk": "#2E2018",
        "text": {"fill": "#EAF2FF", "accent": "#FFD27A", "outline": "#070B1F"},
        "block_emission": 0.22,
        "colors": {"orange": "#E5A54B", "purple": "#7A6FE0", "teal": "#3BB3B3", "red": "#EE6A64",
                   "blue": "#6C9CF5", "green": "#58CC86", "yellow": "#FFD27A"},
        "music": {"style": "calm", "bpm": 76},
        "voice": "am_michael", "speed": 0.88, "sfx_level": 0.7,
    },
    # Mystical twilight: glowing crystals, floating sparkles, dreamy harp + pads.
    "mystic": {
        "world": "mystic",
        "sky": ["#FF9AC8", "#2E0F57"], "sky_strength": 0.85,
        "sun": {"color": [1.0, 0.78, 0.92], "energy": 2.4, "angle": 8},
        "ground": ["#2B1D4E", "#3B2A68"], "stage": "#2C2545", "stage_glow": "#7DF9FF",
        "hills": ["#3B2370", "#4A2C85", "#331E63", "#55339A"],
        "text": {"fill": "#FFF6FF", "accent": "#7DF9FF", "outline": "#22083A"},
        "block_emission": 0.3,
        "colors": {"orange": "#FF9EDB", "purple": "#B47CFF", "teal": "#5CF2E6", "red": "#FF6B9A",
                   "blue": "#7AA8FF", "green": "#7CFFB2", "yellow": "#7DF9FF"},
        "music": {"style": "mystic", "bpm": 84},
        "voice": "bf_emma", "speed": 0.9, "sfx_level": 0.85,
    },
    # Outer space, for teens & adults: sleek type, dark synthwave, deep calm voice,
    # no cartoon sound effects or dancing.
    "space": {
        "world": "space",
        "sky": ["#0B0A26", "#010108"], "sky_strength": 0.75,
        "sun": {"color": [1.0, 1.0, 1.0], "energy": 3.4, "angle": 1.5},
        "ground": ["#5E616E", "#7E818E"], "stage": "#262B3A", "stage_glow": "#00E5FF",
        "text": {"fill": "#FFFFFF", "accent": "#00E5FF", "outline": "#03050C"},
        "font": "assets/fonts/space/SpaceGrotesk-Bold.ttf",       # headlines
        "font_body": "assets/fonts/space/Inter-SemiBold.ttf",     # captions, equations
        "tracking": 1.0, "outline": 0.035, "playful": False,
        "text_panel": {"color": "#060918", "alpha": 0.82, "pad": 0.45, "radius": 0.35},
        "camera": {"elev_scale": 0.6, "lift": 1.3},
        "upright_flat": True,   # flat (one-layer) lessons stand up as a wall facing the camera   # lower and tilted up: more sky, more space
        "block_emission": 0.25,
        "colors": {"orange": "#FF7A3D", "purple": "#8E5BFF", "teal": "#00C8E0", "red": "#FF3B6B",
                   "blue": "#3D7BFF", "green": "#2EE6A6", "yellow": "#00E5FF"},
        "music": {"style": "synthwave", "bpm": 96},
        "voice": "qwen:aiden", "speed": 1.0, "sfx_level": 0.75,   # Qwen3-TTS (most natural)
        "sfx_map": {"boing": "whoosh", "pop_big": "blip", "tada": "chime", "sparkle": "chime",
                    "thud": "whoosh"},
    },
    # Candy land: pastel pink sky, lollipops and gumdrops, bouncy toy music.
    "candy": {
        "world": "candy",
        "sky": ["#FFD1E8", "#7CC8FF"], "sky_strength": 0.7,
        "sun": {"color": [1.0, 0.95, 0.95], "energy": 2.3, "angle": 8},
        "ground": ["#F77FB5", "#FF9BC8"], "stage": "#FFE08A",
        "hills": ["#C9A2FF", "#FFC3A0", "#A0E7E5", "#FFE29A"],
        "text": {"fill": "#FFFFFF", "accent": "#FF3E9E", "outline": "#4A1A4F"},
        "block_emission": 0.05,
        "colors": {"orange": "#FFB347", "purple": "#C08CFF", "teal": "#4FD8C9", "red": "#FF5C8A",
                   "blue": "#5EB8FF", "green": "#6FE08A"},
        "music": {"style": "happy", "bpm": 116, "transpose": 2},
        "voice": "af_kore", "speed": 0.92, "sfx_level": 1.0,
    },
}


# Space-theme settings (a lesson picks one with `setting:`). Each sets the ground, sky, nebula and
# light; blender/space_scenes.py builds the matching props and sky objects.
SPACE_SETTINGS = {
    "moon": {},
    "mars": {"ground": ["#8A3A1C", "#B8522A"], "stage": "#3A1E16", "sky": ["#5A2414", "#0A0406"],
             "sky_strength": 0.8, "nebula": ["#3A1408", "#8A3A1C", "#D07A48"], "nebula_strength": 1.2,
             "sun": {"energy": 3.4, "color": [1.0, 0.86, 0.72], "angle": 4}},
    "orbit": {"stage": "#2A3040", "sky": ["#0A1030", "#010108"], "nebula_strength": 2.0,
              "sun": {"energy": 3.6, "color": [1.0, 0.98, 0.94], "angle": 3}},
    "saturn": {"ground": ["#A8A08E", "#E4DCCB"], "stage": "#2E2A34", "sky": ["#14101E", "#010108"],
               "nebula": ["#3A2A5A", "#9A7A5A", "#E6C890"], "nebula_strength": 1.6,
               "sun": {"energy": 3.0, "color": [1.0, 0.95, 0.85], "angle": 4}},
    "europa": {"ground": ["#A9C4D6", "#EAF4FA"], "stage": "#1C2A3A", "sky": ["#0C1428", "#010108"],
               "nebula": ["#1C3A6A", "#3A7ABF", "#9FE8FF"], "nebula_strength": 1.8,
               "sun": {"energy": 2.6, "color": [0.86, 0.94, 1.0], "angle": 4}},
    "asteroids": {"ground": ["#34302C", "#57504A"], "stage": "#1E1E26", "sky": ["#0A0A12", "#010104"],
                  "nebula": ["#2A1C4A", "#6A3A5A", "#C89060"], "nebula_strength": 1.4,
                  "sun": {"energy": 4.2, "color": [1.0, 0.97, 0.9], "angle": 2}},
    "nebula": {"ground": ["#120A26", "#2A1450"], "stage": "#1A1030", "sky": ["#2A0E4A", "#06020F"],
               "sky_strength": 0.9, "nebula": ["#6A1CAF", "#FF4FA8", "#3FE0FF"], "nebula_strength": 6.5,
               "sun": {"energy": 2.4, "color": [1.0, 0.85, 1.0], "angle": 8}},
    "blackhole": {"ground": ["#16161C", "#2A2A34"], "stage": "#141420", "sky": ["#0A0610", "#000002"],
                  "nebula": ["#3A1A0A", "#8A4A1A", "#FFB070"], "nebula_strength": 1.3,
                  "sun": {"energy": 2.8, "color": [1.0, 0.82, 0.6], "angle": 6}},
    "jungle": {"ground": ["#123230", "#24584A"], "stage": "#122426", "sky": ["#1E3A4A", "#03060C"],
               "sky_strength": 0.85, "nebula": ["#0E4A4A", "#2AAF8A", "#B6FF7A"], "nebula_strength": 2.2,
               "sun": {"energy": 2.4, "color": [0.8, 1.0, 0.92], "angle": 8}},
    "lava": {"ground": ["#120E0C", "#2A201C"], "stage": "#1A1412", "sky": ["#5A1406", "#0A0202"],
             "sky_strength": 0.85, "nebula": ["#4A0A04", "#B0300A", "#FF8A3A"], "nebula_strength": 1.8,
             "sun": {"energy": 2.8, "color": [1.0, 0.7, 0.5], "angle": 6}},
    "galaxy": {"stage": "#2A2E3E", "sky": ["#0A0A24", "#010108"], "nebula_strength": 2.2,
               "sun": {"energy": 3.2, "color": [0.92, 0.94, 1.0], "angle": 4}},
}


def resolve(lesson: dict, theme_name: str | None) -> tuple[str, dict]:
    """Return (name, theme dict). The lesson's own voice/speed/music apply to the
    lesson's main theme; other themes use their own unless the lesson has
    `theme_overrides: {night: {voice: ...}}`."""
    main = lesson.get("theme", "meadow")
    name = theme_name or main
    if name not in THEMES:
        raise SystemExit(f"unknown theme {name!r}; available: {', '.join(THEMES)}")
    theme = deepcopy(THEMES[name])
    theme["name"] = name
    if name == main:
        for k in ("voice", "speed"):
            if k in lesson:
                theme[k] = lesson[k]
        theme["music"].update(lesson.get("music", {}))
    else:
        theme["music"]["seed"] = lesson.get("music", {}).get("seed", 0)
    if theme.get("world") == "space" and lesson.get("setting"):
        st = lesson["setting"]
        if st not in SPACE_SETTINGS:
            raise SystemExit(f"unknown setting {st!r}; available: {', '.join(SPACE_SETTINGS)}")
        theme.update(deepcopy(SPACE_SETTINGS[st]))
        theme["setting"] = st
    over = lesson.get("theme_overrides", {}).get(name, {})
    music = over.pop("music", None) if isinstance(over, dict) else None
    theme.update(over)
    if music:
        theme["music"].update(music)
    return name, theme
