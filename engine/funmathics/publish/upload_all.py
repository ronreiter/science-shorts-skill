"""Upload every unpublished Short, one by one, with a status line per video. One platform per run.

  uv run funmathics upload-all                     # dry run: the YouTube queue in order, nothing sent
  uv run funmathics upload-all --upload            # upload them all (public, the config's privacy)
  uv run funmathics upload-all --upload --limit 5 --privacy private
  uv run funmathics upload-all --upload --every 4  # keep going: a new pass every 4 hours until all are up
  uv run funmathics upload-all --platform tiktok --upload --every 4       # the same for TikTok
  uv run funmathics upload-all --platform instagram --upload --every 4    # and for Instagram Reels

Each platform keeps its own posting record, status file (out/upload-status[-<platform>].json) and stop file
(out/.upload-stop[-<platform>]), so a run per platform can go at the same time. Before the first upload the
run checks that it is connected to the account named in funmathics.yaml (publish.<platform>.account or
.channel), and refuses to post anywhere else.

Each video goes through the same path as `upload-short`: channel check, upload, wait for processing, cover as
thumbnail, record in the posting state (so nothing is ever uploaded twice). Progress is printed and written
to out/upload-status.json. Safe to stop and re-run at any time; it continues with the next unpublished Short.

Stops by itself when YouTube's daily upload quota is used up (re-run tomorrow), after 3 failures in a row, or
when out/.upload-stop exists (touch it to stop after the current video).

Covers: YouTube also caps how many covers (thumbnails) can be set in a while. A Short whose cover was refused
is recorded as "thumbnail pending"; every pass first sets the pending covers, and a pass stops uploading when
YouTube refuses covers for that reason, so no more Shorts go up showing a video frame instead of their cover.

With --every HOURS it does not exit after a pass that left videos behind (quota used up, failures): it waits
that long and tries again, until nothing is left to upload. The wait shows as "next_try" in the status file;
touching out/.upload-stop also ends the wait.

Never retried automatically (to avoid duplicates): a video left "uploading" by an interrupted run, or one
whose outcome was unclear after the file was sent (TikTok or Instagram stopped answering). It may be live
already: check the app or Studio, then record it or reset it.

Instagram and TikTok cap posts per day too: Instagram's rolling 24-hour publishing limit is checked before
each upload, and TikTok's "too many posts" / "too many pending in the inbox" answers end the pass like a
YouTube quota. TikTok's inbox mode (the default until TikTok audits the app) sends each video to the TikTok
app as a draft to post with one tap; such videos are recorded as "in inbox".
"""
from __future__ import annotations

import datetime as dt
import json
import time
from pathlib import Path

from ..config import OUT, settings, video_is_current
from . import instagram, state, tiktok, youtube

STATUS = OUT / "upload-status.json"
STOP = OUT / ".upload-stop"
PLATFORMS = ("youtube", "tiktok", "instagram")
QUOTA = ("quotaExceeded", "uploadLimitExceeded", "dailyLimitExceeded", "rateLimitExceeded",
         # TikTok: daily post cap, too many drafts waiting in the inbox, API rate limit
         "spam_risk_too_many_posts", "spam_risk_too_many_pending_share", "spam_risk_user_banned_from_posting",
         "rate_limit_exceeded",
         # Instagram: rolling 24-hour publishing limit / app rate limit
         "publishing limit", "Application request limit reached", "'code': 4,", "'code': 9,")
NAMES = {"youtube": "YouTube", "tiktok": "TikTok", "instagram": "Instagram"}


def module(platform: str):
    return {"youtube": youtube, "tiktok": tiktok, "instagram": instagram}[platform]


def status_path(platform: str = "youtube") -> Path:
    return STATUS if platform == "youtube" else STATUS.with_name(f"upload-status-{platform}.json")


def stop_path(platform: str = "youtube") -> Path:
    return STOP if platform == "youtube" else STOP.with_name(f".upload-stop-{platform}")


def queue(platform: str = "youtube") -> tuple[list[Path], list[str]]:
    """(videos to upload in render order, ids left 'uploading' by an interrupted run)."""
    con = state.db()
    maxa = settings()["publish"].get("max_attempts", 3)
    todo, stuck = [], []
    for mp4 in sorted(OUT.glob("*-2d.mp4"), key=lambda p: p.stat().st_mtime):
        if not mp4.with_suffix(".json").exists() or mp4.name.endswith(".part.mp4"):
            continue
        if not video_is_current(mp4.stem, OUT):
            continue        # older than its script or the kit: wait for the re-render
        row = state.get(con, mp4.stem, platform)
        if not row:
            todo.append(mp4)
        elif row["status"] == "uploading":
            stuck.append(mp4.stem)
        elif row["status"] == "failed" and row["attempts"] < maxa:
            todo.append(mp4)
    return todo, stuck


def pending_covers(con=None) -> list[tuple[str, str]]:
    """(video id, YouTube id) of posted Shorts whose cover has not been set yet."""
    con = con or state.db()
    return con.execute("SELECT video, remote_id FROM posts WHERE platform='youtube' AND status='posted' "
                       "AND error LIKE ? ORDER BY updated", (youtube.THUMB_PENDING + "%",)).fetchall()


def fix_covers(con=None) -> bool:
    """Set the pending covers. False if YouTube's cover limit stopped it (try again later)."""
    con = con or state.db()
    todo = pending_covers(con)
    if todo:
        print(f"[upload-all] setting {len(todo)} pending cover(s) first")
    for video, rid in todo:
        cover = youtube.cover_for(OUT / f"{video}.mp4")
        if not cover:
            print(f"  {video}: no cover file (run `funmathics covers`), skipped")
            continue
        try:
            youtube.set_thumbnail(rid, cover)
        except Exception as e:
            err = f"{type(e).__name__}: {e}"[:400]
            state.mark(con, video, "youtube", "posted", error=f"{youtube.THUMB_PENDING}: {err}")
            if youtube.is_thumbnail_limit(err):
                print(f"  {video}: YouTube's cover limit reached, will retry later")
                return False
            print(f"  {video}: cover not set ({err[:150]})")
            continue
        state.mark(con, video, "youtube", "posted")             # clears the note
        print(f"  {video}: cover set")
    return True


def _is_quota(e: Exception) -> bool:
    return any(q in str(e) for q in QUOTA)


def _write(status: dict, platform: str = "youtube") -> None:
    status["updated"] = dt.datetime.now().isoformat(timespec="seconds")
    status_path(platform).write_text(json.dumps(status, indent=2))


def _where(platform: str) -> str:
    cfg = settings()["publish"].get(platform) or {}
    return repr(cfg.get("channel") if platform == "youtube" else cfg.get("account") or "(not set)")


def run(upload: bool = False, limit: int | None = None, privacy: str | None = None, pause: float = 5,
        platform: str = "youtube") -> int:
    if platform != "youtube":
        return run_other(platform, upload, limit, pause)
    todo, stuck = queue()
    posted = sum(1 for r in state.all_rows(state.db()) if r[1] == "youtube" and r[2] == "posted")
    if limit is not None:
        todo = todo[:limit]
    priv = privacy or settings()["publish"]["youtube"].get("privacy", "public")
    print(f"{posted} already on YouTube, {len(todo)} to upload now ({priv}), "
          f"channel {settings()['publish']['youtube'].get('channel')!r}")
    for s in stuck:
        print(f"  skipped (interrupted mid-upload, check Studio first): {s}")
    covers = pending_covers()
    if covers:
        print(f"  {len(covers)} posted Short(s) still waiting for their cover: {', '.join(v for v, _ in covers)}")
    if not upload:
        for i, mp4 in enumerate(todo, 1):
            meta = json.loads(mp4.with_suffix(".json").read_text())
            print(f"  [{i}/{len(todo)}] {mp4.stem:44s} {meta['title']}")
        print("\nDry run: nothing was sent. Add --upload to upload them.")
        return 0

    STOP.unlink(missing_ok=True)
    status = {"privacy": priv, "total": len(todo), "done": 0, "failed": 0, "current": None,
              "stopped": None, "videos": []}
    con, fails, t0 = state.db(), 0, time.time()
    youtube.check_channel()                                  # refuse the whole run on the wrong channel
    if covers and not fix_covers(con):
        todo = []
        status["stopped"] = "cover limit reached (pending covers first)"
        print("[upload-all] not uploading more until the pending covers are set")
    for i, mp4 in enumerate(todo, 1):
        if STOP.exists():
            status["stopped"] = "stop file"
            print("[upload-all] stop file found: stopping")
            break
        meta = json.loads(mp4.with_suffix(".json").read_text())
        tag = f"[{i}/{len(todo)}]"
        print(f"\n{tag} {meta['title']}  ({mp4.stem})", flush=True)
        status["current"] = mp4.stem
        _write(status)
        start = time.time()
        state.mark(con, mp4.stem, "youtube", "uploading", bump=True)
        try:
            vid, url = youtube.upload(mp4, meta, privacy)
        except Exception as e:
            err = f"{type(e).__name__}: {e}"[:500]
            # the upload request itself failed, so nothing is on YouTube: safe to retry next run
            state.mark(con, mp4.stem, "youtube", "failed", error=err)
            status["videos"].append({"id": mp4.stem, "title": meta["title"], "result": "failed", "error": err[:200]})
            if _is_quota(e):
                status["stopped"] = "daily quota used up"
                print(f"{tag} STOPPED: YouTube's daily upload quota is used up. Re-run tomorrow to continue.")
                _write(status)
                break
            fails += 1
            status["failed"] += 1
            print(f"{tag} FAILED: {err[:200]}")
            if fails >= 3:
                status["stopped"] = "3 failures in a row"
                print("[upload-all] 3 failures in a row: stopping")
                _write(status)
                break
            continue
        fails = 0
        terr = youtube.last_thumbnail_error
        state.mark(con, mp4.stem, "youtube", "posted", vid, url,
                   error=f"{youtube.THUMB_PENDING}: {terr}" if terr else "")
        status["done"] += 1
        status["videos"].append({"id": mp4.stem, "title": meta["title"], "result": "posted", "url": url,
                                 "seconds": round(time.time() - start), **({"cover": "pending"} if terr else {})})
        left = len(todo) - i
        avg = (time.time() - t0) / i
        print(f"{tag} OK {url}  ({time.time() - start:.0f}s; {status['done']} done, {left} left"
              + (f", ~{left * avg / 60:.0f} min to go" if left else "") + ")")
        _write(status)
        if terr and youtube.is_thumbnail_limit(terr):
            status["stopped"] = "cover limit reached"
            print(f"{tag} YouTube refused the cover (too many covers recently): stopping so no more Shorts "
                  "go up without one. The pending covers are set first on the next pass.")
            break
        if left and pause:
            time.sleep(pause)
    status["current"] = None
    _write(status)
    print(f"\n[upload-all] {status['done']} uploaded, {status['failed']} failed"
          + (f", stopped: {status['stopped']}" if status["stopped"] else "") + f". Status: {STATUS}")
    return 1 if status["failed"] else 0


def run_other(platform: str, upload: bool = False, limit: int | None = None, pause: float = 5) -> int:
    """upload-all for TikTok or Instagram: same queue, record and stop rules as YouTube, no separate covers
    (both take the cover from a frame of the video: publish.<platform>.cover_ms)."""
    mod, name, stop = module(platform), NAMES[platform], stop_path(platform)
    todo, stuck = queue(platform)
    posted = sum(1 for r in state.all_rows(state.db()) if r[1] == platform and r[2] == "posted")
    if limit is not None:
        todo = todo[:limit]
    print(f"{posted} already on {name}, {len(todo)} to upload now, account {_where(platform)}")
    for s in stuck:
        print(f"  skipped (sent, outcome unknown: check the {name} app first): {s}")
    if not upload:
        for i, mp4 in enumerate(todo, 1):
            meta = json.loads(mp4.with_suffix(".json").read_text())
            print(f"  [{i}/{len(todo)}] {mp4.stem:44s} {meta['title']}")
        print("\nDry run: nothing was sent. Add --upload to upload them.")
        return 0

    stop.unlink(missing_ok=True)
    status = {"platform": platform, "total": len(todo), "done": 0, "failed": 0, "current": None,
              "stopped": None, "videos": []}
    con, fails, t0 = state.db(), 0, time.time()
    mod.check_account()                                      # refuse the whole run on the wrong account
    for i, mp4 in enumerate(todo, 1):
        if stop.exists():
            status["stopped"] = "stop file"
            print("[upload-all] stop file found: stopping")
            break
        if platform == "instagram" and (room := instagram.publishing_room()) is not None and room <= 0:
            status["stopped"] = "daily quota used up"
            print("[upload-all] Instagram's 24-hour publishing limit is used up: stopping")
            break
        meta = json.loads(mp4.with_suffix(".json").read_text())
        tag = f"[{i}/{len(todo)}]"
        print(f"\n{tag} {meta['title']}  ({mp4.stem})", flush=True)
        status["current"] = mp4.stem
        _write(status, platform)
        start = time.time()
        state.mark(con, mp4.stem, platform, "uploading", bump=True)
        try:
            rid, url = mod.upload(mp4, meta)
        except state.MaybePosted as e:
            # the file was sent and may be live: leave it "uploading" so it is never sent twice
            state.mark(con, mp4.stem, platform, "uploading", error=str(e)[:500])
            status["videos"].append({"id": mp4.stem, "title": meta["title"], "result": "unknown", "error": str(e)[:200]})
            status["stopped"] = "outcome unknown"
            print(f"{tag} UNKNOWN: {e}. Stopping: check the {name} app, then record or reset it.")
            break
        except Exception as e:
            err = f"{type(e).__name__}: {e}"[:500]
            state.mark(con, mp4.stem, platform, "failed", error=err)
            status["videos"].append({"id": mp4.stem, "title": meta["title"], "result": "failed", "error": err[:200]})
            if _is_quota(e):
                status["stopped"] = "daily quota used up"
                print(f"{tag} STOPPED: {name}'s posting limit is reached for now. The next pass continues.")
                break
            fails += 1
            status["failed"] += 1
            print(f"{tag} FAILED: {err[:200]}")
            if fails >= 3:
                status["stopped"] = "3 failures in a row"
                print("[upload-all] 3 failures in a row: stopping")
                break
            continue
        fails = 0
        inbox = platform == "tiktok" and url == "send_to_user_inbox"
        state.mark(con, mp4.stem, platform, "posted", rid, "" if inbox else url,
                   error="in inbox: post it from the TikTok app" if inbox else "")
        status["done"] += 1
        status["videos"].append({"id": mp4.stem, "title": meta["title"], "result": "in inbox" if inbox else "posted",
                                 "url": url, "seconds": round(time.time() - start)})
        left = len(todo) - i
        avg = (time.time() - t0) / i
        print(f"{tag} OK {'sent to the TikTok inbox (tap to post)' if inbox else url}  "
              f"({time.time() - start:.0f}s; {status['done']} done, {left} left"
              + (f", ~{left * avg / 60:.0f} min to go" if left else "") + ")")
        _write(status, platform)
        if left and pause:
            time.sleep(pause)
    status["current"] = None
    _write(status, platform)
    print(f"\n[upload-all] {name}: {status['done']} uploaded, {status['failed']} failed"
          + (f", stopped: {status['stopped']}" if status["stopped"] else "") + f". Status: {status_path(platform)}")
    return 1 if status["failed"] else 0


def loop(every: float, upload: bool = True, limit: int | None = None, privacy: str | None = None,
         pause: float = 5, sleep=time.sleep, platform: str = "youtube") -> int:
    """Run passes every `every` hours until the queue is empty (or the platform's stop file appears)."""
    stop, n = stop_path(platform), 0
    while True:
        n += 1
        print(f"\n[upload-all] {NAMES[platform]} pass {n} at {dt.datetime.now():%Y-%m-%d %H:%M}", flush=True)
        try:
            run(upload, limit, privacy, pause, platform=platform)
        except SystemExit:                          # wrong account / not connected: never retry blindly
            raise
        except Exception as e:                      # e.g. network down before the first upload: try later
            print(f"[upload-all] pass {n} failed: {type(e).__name__}: {e}"[:300])
        if stop.exists():
            print("[upload-all] stop file found: not scheduling another pass")
            return 0
        todo, stuck = queue(platform)
        covers = pending_covers() if platform == "youtube" else []
        if stuck and platform != "youtube":
            print(f"[upload-all] {len(stuck)} video(s) with an unknown outcome: check the app, then record or "
                  "reset them. Not going on until then, so nothing is posted twice.")
            return 1
        if not todo and not covers:
            print("[upload-all] nothing left to upload: done")
            return 0
        nxt = dt.datetime.now() + dt.timedelta(hours=every)
        print(f"[upload-all] {len(todo)} left, {len(covers)} cover(s) pending; next pass at {nxt:%Y-%m-%d %H:%M} (every {every:g} h). "
              f"Ctrl-C or touch {stop} to stop.", flush=True)
        sp = status_path(platform)
        status = json.loads(sp.read_text()) if sp.exists() else {}
        status.update(next_try=nxt.isoformat(timespec="seconds"), left=len(todo))
        _write(status, platform)
        end = time.time() + every * 3600
        while time.time() < end:                    # wake each minute so the stop file works mid-wait
            if stop.exists():
                print("[upload-all] stop file found during the wait: stopping")
                return 0
            sleep(min(60, max(0, end - time.time())))
