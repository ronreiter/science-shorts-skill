"""Post rendered videos (out/*.mp4 + .json) to every enabled platform, oldest first."""
from __future__ import annotations

import json
import traceback
from pathlib import Path

from ..config import OUT, settings
from . import instagram, state, tiktok, youtube

UPLOADERS = {"youtube": youtube, "instagram": instagram, "tiktok": tiktok}


def queue(platforms: list[str]) -> list[Path]:
    """Rendered videos that still need posting somewhere, in render order."""
    con = state.db()
    cfg = settings()["publish"]
    maxa = cfg.get("max_attempts", 3)
    need_ok = cfg.get("require_approval", True)
    out = []
    for mp4 in sorted(OUT.glob("*.mp4"), key=lambda p: p.stat().st_mtime):
        if mp4.stem.endswith("-preview") or not mp4.with_suffix(".json").exists():
            continue
        if need_ok and state.review(con, mp4.stem) != "approved":
            continue  # waiting for `funmathics approve`
        for p in platforms:
            row = state.get(con, mp4.stem, p)
            if not row or (row["status"] != "posted" and row["attempts"] < maxa):
                out.append(mp4)
                break
    return out


def publish(limit: int | None = None, platforms: list[str] | None = None, dry_run: bool = False) -> int:
    cfg = settings()["publish"]
    platforms = platforms or cfg["platforms"]
    limit = cfg.get("per_run", 1) if limit is None else limit
    con = state.db()
    maxa = cfg.get("max_attempts", 3)
    failures = 0
    for mp4 in queue(platforms)[:limit]:
        meta = json.loads(mp4.with_suffix(".json").read_text())
        report = []
        for p in platforms:
            row = state.get(con, mp4.stem, p)
            if row and (row["status"] == "posted" or row["attempts"] >= maxa):
                continue
            if dry_run:
                print(f"[dry-run] would post {mp4.name} to {p}")
                continue
            print(f"[publish] {mp4.name} -> {p} ...", flush=True)
            state.mark(con, mp4.stem, p, "uploading", bump=True)
            try:
                rid, url = UPLOADERS[p].upload(mp4, meta)
                state.mark(con, mp4.stem, p, "posted", rid, url)
                print(f"[publish] {p}: {url}")
                report.append(f"✅ {p}: {url}")
            except Exception as e:  # keep going with the other platforms
                failures += 1
                state.mark(con, mp4.stem, p, "failed", error=f"{type(e).__name__}: {e}"[:500])
                print(f"[publish] {p} FAILED: {e}")
                report.append(f"❌ {p}: {str(e)[:150]}")
                traceback.print_exc()
        if report and (settings().get("notify") or {}).get("whatsapp", {}).get("on_publish", True):
            from ..notify import send_text
            send_text(f"FunMathics posted \"{meta['title']}\"\n" + "\n".join(report))
    return failures


def status() -> None:
    rows = state.all_rows(state.db())
    if not rows:
        print("Nothing published yet.")
    for video, platform, st, url, attempts, err, updated in rows:
        print(f"{updated}  {video:40s} {platform:10s} {st:9s} {url or (err or '')[:80]}")
    pending = queue(settings()["publish"]["platforms"])
    print(f"\n{len(pending)} rendered video(s) waiting to be posted.")


def videos() -> list[Path]:
    return [p for p in sorted(OUT.glob("*.mp4"), key=lambda p: p.stat().st_mtime)
            if not p.stem.endswith("-preview") and p.with_suffix(".json").exists()]


def review_list() -> None:
    con = state.db()
    rows = [(p, state.review(con, p.stem) or "pending") for p in videos()]
    for p, v in rows:
        meta = json.loads(p.with_suffix(".json").read_text())
        print(f"{v:9s} {p.stem:40s} {meta.get('duration', 0):5.1f}s  {meta.get('title', '')}")
    n = sum(v == "pending" for _, v in rows)
    print(f"\n{n} video(s) waiting for review. Watch them in {OUT}, then:")
    print("  uv run funmathics approve <name> [<name>...]   (or --all)")
    print("  uv run funmathics reject <name> --note 'why'")


def set_verdict(names: list[str], verdict: str, note: str = "", all_pending: bool = False) -> None:
    con = state.db()
    known = {p.stem for p in videos()}
    if all_pending:
        names = [n for n in known if state.review(con, n) is None]
    for n in names:
        n = Path(n).stem
        if n not in known:
            print(f"unknown video: {n}")
            continue
        state.set_review(con, n, verdict, note)
        print(f"{verdict}: {n}")
