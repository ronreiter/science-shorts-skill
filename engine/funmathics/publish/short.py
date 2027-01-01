"""Upload one Short to the configured YouTube channel (publish.youtube.channel), with its cover as thumbnail.

  uv run funmathics upload-short black-body-radiation-2d                  # dry run: shows everything, sends nothing
  uv run funmathics upload-short black-body-radiation-2d --upload --privacy private
  uv run funmathics upload-short black-body-radiation-2d --existing <youtube-video-id>   # already on the channel

Without --upload nothing touches the network, the credentials or the posting record. With --upload it checks
that the authorized channel is the configured one, uploads, sets the cover as thumbnail and records the post
(so the scheduled `funmathics publish` never posts it again).
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .. import captions
from ..config import OUT, secret_path, settings
from . import state, youtube


def _resolve(target: str) -> Path:
    p = Path(target)
    mp4 = p if p.suffix == ".mp4" else OUT / f"{p.stem}.mp4"
    if not mp4.exists():
        raise SystemExit(f"no rendered video {mp4}")
    if not mp4.with_suffix(".json").exists():
        raise SystemExit(f"no metadata {mp4.with_suffix('.json')} (render it with `funmathics explain`)")
    return mp4


def _probe(mp4: Path) -> str:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:format=duration", "-of", "default=nw=1", str(mp4)],
                       capture_output=True, text=True)
    kv = dict(line.split("=", 1) for line in r.stdout.split() if "=" in line)
    return f"{kv.get('width')}x{kv.get('height')}, {float(kv.get('duration', 0)):.1f}s, {mp4.stat().st_size / 1e6:.1f} MB"


def next_unpublished() -> Path:
    """The oldest rendered explainer (render order, as the scheduled publisher uses) not yet on YouTube."""
    con = state.db()
    for mp4 in sorted(OUT.glob("*-2d.mp4"), key=lambda p: p.stat().st_mtime):
        if not mp4.with_suffix(".json").exists():
            continue
        row = state.get(con, mp4.stem, "youtube")
        if not row or row["status"] != "posted":
            return mp4
    raise SystemExit("every rendered explainer is already on YouTube")


def update(target: str, thumbnail: bool = False, public: bool = False) -> int:
    """Act on a Short that is already on the channel (from the posting record): set its cover, make it public."""
    mp4 = _resolve(target)
    row = state.get(state.db(), mp4.stem, "youtube")
    if not row or row["status"] != "posted" or not row["remote_id"]:
        raise SystemExit(f"{mp4.stem} is not recorded as posted on YouTube")
    vid = row["remote_id"]
    yt = youtube._service()
    print(f"channel    {youtube.check_channel(yt)}")
    print(f"video      {mp4.stem} -> {row['url']}")
    if thumbnail:
        cover = youtube.cover_for(mp4)
        if not cover:
            raise SystemExit(f"no cover for {mp4.stem}: run `funmathics covers`")
        youtube.set_thumbnail(vid, cover, yt)
        state.mark(state.db(), mp4.stem, "youtube", "posted")      # clears a "thumbnail pending" note
        print(f"thumbnail  set from {cover.name}")
    if public:
        st = youtube.set_privacy(vid, "public", yt)
        print(f"privacy    {st['privacyStatus']}")
    return 0


def run(target: str | None, upload: bool = False, privacy: str | None = None, existing: str | None = None) -> int:
    mp4 = _resolve(target) if target else next_unpublished()
    meta = json.loads(mp4.with_suffix(".json").read_text())
    cfg = settings()["publish"]["youtube"]
    body = youtube.request_body(meta, privacy)
    cover = youtube.cover_for(mp4)
    con = state.db()
    row = state.get(con, mp4.stem, "youtube")

    if existing:
        url = f"https://youtube.com/shorts/{existing}"
        state.mark(con, mp4.stem, "youtube", "posted", existing, url)
        print(f"recorded {mp4.stem} as already on YouTube: {url} (it will not be uploaded again)")
        return 0

    sn, st = body["snippet"], body["status"]
    print(f"video      {mp4}  ({_probe(mp4)})")
    print(f"channel    {cfg.get('channel') or '(any: set publish.youtube.channel)'}  (checked against the authorized channel before upload)")
    print(f"title      {sn['title']}")
    print(f"privacy    {st['privacyStatus']}   made for kids: {st['selfDeclaredMadeForKids']}   category: {sn['categoryId']}")
    print(f"thumbnail  {cover if cover else '(none: run `funmathics covers`)'}")
    print(f"tags       {', '.join(sn['tags'])}")
    print("description:\n  " + sn["description"].replace("\n", "\n  "))
    if row and row["status"] == "posted":
        print(f"\nALREADY POSTED: {row['url']}  (nothing to do)")
        return 0

    missing = [n for n in (youtube.CLIENT, youtube.TOKEN) if not secret_path(n).exists()]
    if not upload:
        print("\nDry run: nothing was sent.")
        if missing:
            print(f"Missing credentials: {', '.join(missing)} in {secret_path(youtube.CLIENT).parent}")
            print("  see docs/AUTOMATION.md (YouTube) and run `uv run funmathics auth youtube` once")
        print(f"To upload: uv run funmathics upload-short {mp4.stem} --upload [--privacy private|unlisted|public]")
        return 0
    if missing:
        raise SystemExit(f"missing {', '.join(missing)}: run `uv run funmathics auth youtube` first")

    state.mark(con, mp4.stem, "youtube", "uploading", bump=True)
    try:
        vid, url = youtube.upload(mp4, meta, privacy)
    except Exception as e:
        state.mark(con, mp4.stem, "youtube", "failed", error=f"{type(e).__name__}: {e}"[:500])
        raise
    note = f"{youtube.THUMB_PENDING}: {youtube.last_thumbnail_error}" if youtube.last_thumbnail_error else ""
    state.mark(con, mp4.stem, "youtube", "posted", vid, url, error=note)
    print(f"uploaded: {url}" + (f"  (cover not set yet: `upload-short {mp4.stem} --set-thumbnail` later)" if note else ""))
    return 0
