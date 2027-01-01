"""Per-platform titles and captions from a rendered video's metadata (out/<name>.json)."""
from __future__ import annotations

import re

from .config import settings


def _tags(meta: dict) -> list[str]:
    """Metadata tags as text: yaml reads an unquoted tag like 1945 as a number."""
    return [str(t) for t in meta.get("tags") or [] if str(t).strip()]


def hashtags(meta: dict) -> list[str]:
    cfg = settings()["captions"]["hashtags"]
    key = "explainer" if meta.get("format") == "2d-explainer" and "explainer" in cfg else meta.get("audience", "kids")
    tags = list(cfg.get(key, cfg["kids"]))
    for t in _tags(meta):
        h = "#" + re.sub(r"[^A-Za-z0-9]", "", t.title() if " " in t else t).lower()
        if len(h) > 2 and h not in tags:
            tags.append(h)
    return tags[:12]


def _desc(meta: dict) -> str:
    return " ".join((meta.get("description") or "").split())


def youtube(meta: dict) -> dict:
    title = meta["title"].strip()
    if len(title) > 92:
        title = title[:89].rstrip() + "..."
    tags = hashtags(meta)
    follow = (settings()["publish"].get("youtube") or {}).get("follow_line") or settings()["captions"]["follow_line"]
    body = "\n\n".join(filter(None, [_desc(meta), follow,
                                    " ".join(["#Shorts", *tags])]))
    return {"title": title, "description": body[:4900],
            "tags": list(dict.fromkeys([*(t.lstrip("#") for t in tags), *_tags(meta)]))}


def _follow(platform: str) -> str:
    return (settings()["publish"].get(platform) or {}).get("follow_line") or settings()["captions"]["follow_line"]


def instagram(meta: dict) -> str:
    return "\n\n".join(filter(None, [meta["title"], _desc(meta), _follow("instagram"),
                                    " ".join(hashtags(meta))]))[:2150]


def tiktok(meta: dict) -> str:
    return " ".join([meta["title"], *hashtags(meta)])[:2150]
