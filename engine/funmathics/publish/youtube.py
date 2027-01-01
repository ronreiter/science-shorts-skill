"""YouTube Shorts upload via the official YouTube Data API v3.

One-time: put an OAuth "Desktop app" client JSON at ~/.config/funmathics/youtube_client_secret.json
and run `funmathics auth youtube` (opens the browser once; a refresh token is stored).
"""
from __future__ import annotations

from pathlib import Path

from .. import captions
from ..config import secret_path, settings

UPLOAD = "https://www.googleapis.com/auth/youtube.upload"      # videos.insert, thumbnails.set
READONLY = "https://www.googleapis.com/auth/youtube.readonly"  # channels.list (the channel check)
MANAGE = "https://www.googleapis.com/auth/youtube"             # videos.update (privacy, details) - opt-in
SCOPES = [UPLOAD, READONLY]  # the minimum; requested_scopes() adds MANAGE when publish.youtube.manage_videos


def requested_scopes() -> list[str]:
    return SCOPES + ([MANAGE] if settings()["publish"]["youtube"].get("manage_videos") else [])
TOKEN = "youtube_token.json"
CLIENT = "youtube_client_secret.json"


def auth() -> None:
    from google_auth_oauthlib.flow import InstalledAppFlow

    client = secret_path(CLIENT)
    if not client.exists():
        raise SystemExit(f"Missing {client} - see docs/AUTOMATION.md (YouTube)")
    flow = InstalledAppFlow.from_client_secrets_file(str(client), requested_scopes())
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    secret_path(TOKEN).write_text(creds.to_json())
    secret_path(TOKEN).chmod(0o600)
    yt = _service(creds)
    ch = yt.channels().list(part="snippet", mine=True).execute().get("items", [])
    print("YouTube connected:", ch[0]["snippet"]["title"] if ch else "(no channel on this account!)")
    check_scopes()


def granted_scopes() -> list[str]:
    """What Google says the current access token carries (asks Google's tokeninfo; prints no token)."""
    import json
    import urllib.parse
    import urllib.request

    url = "https://oauth2.googleapis.com/tokeninfo?" + urllib.parse.urlencode({"access_token": _creds().token})
    return sorted(json.load(urllib.request.urlopen(url, timeout=30)).get("scope", "").split())


def check_scopes() -> list[str]:
    want, got = requested_scopes(), granted_scopes()
    missing = [s for s in want if s not in got]
    print("requested:", " ".join(want))
    print("granted:  ", " ".join(got))
    print("missing:  ", " ".join(missing) if missing else "none")
    if missing:
        print("-> run `uv run funmathics auth youtube` again (from the funmathics folder) and allow them")
    return missing


def _creds():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    path = secret_path(TOKEN)
    if not path.exists():
        raise RuntimeError("YouTube not connected: run `funmathics auth youtube`")
    # the scopes stored with the token (what was granted), not requested_scopes(): asking Google to refresh
    # with a scope that was never granted fails, which would break uploads until the next sign-in
    creds = Credentials.from_authorized_user_file(str(path))
    if not creds.valid and creds.refresh_token:
        creds.refresh(Request())
        path.write_text(creds.to_json())
    return creds


def _service(creds=None):
    from googleapiclient.discovery import build

    return build("youtube", "v3", credentials=creds or _creds(), cache_discovery=False)


def channel_title(yt=None) -> str:
    items = (yt or _service()).channels().list(part="snippet", mine=True).execute().get("items", [])
    return items[0]["snippet"]["title"] if items else ""


def check_channel(yt=None) -> str:
    """Refuse to upload unless the authorized channel is the configured one (publish.youtube.channel)."""
    want = settings()["publish"]["youtube"].get("channel")
    got = channel_title(yt)
    if want and got != want:
        raise RuntimeError(f"YouTube is authorized for channel {got or '(none)'!r}, not {want!r}: "
                           f"run `funmathics auth youtube` again and pick {want!r} on Google's account screen")
    return got


def request_body(meta: dict, privacy: str | None = None) -> dict:
    """Exactly what videos.insert sends (also shown by `funmathics upload-short` without --upload)."""
    cfg = settings()["publish"]["youtube"]
    cap = captions.youtube(meta)
    return {
        "snippet": {"title": cap["title"], "description": cap["description"], "tags": cap["tags"][:30],
                    "categoryId": cfg.get("category_id", "27"), "defaultLanguage": "en",
                    "defaultAudioLanguage": "en"},
        # COPPA: kids' lessons must be declared "made for kids".
        "status": {"privacyStatus": privacy or cfg.get("privacy", "public"),
                   "selfDeclaredMadeForKids": meta.get("audience", "kids") == "kids",
                   "embeddable": True},
    }


def cover_for(video: Path) -> Path | None:
    c = video.with_name(f"{video.stem}-cover.jpg")
    return c if c.exists() else None


THUMB_PENDING = "thumbnail pending"   # posting-record note: posted, but its cover still has to be set
last_thumbnail_error: str | None = None   # set by upload(): why the cover was refused, or None


def is_thumbnail_limit(err: str) -> bool:
    """YouTube's separate cap on cover uploads ("uploaded too many thumbnails recently")."""
    return "uploadRateLimitExceeded" in err or "too many thumbnails" in err


def upload(video: Path, meta: dict, privacy: str | None = None) -> tuple[str, str]:
    """Upload and set the cover. A refused cover never fails the upload: it is left in
    `last_thumbnail_error` for the caller to record and retry later."""
    from googleapiclient.http import MediaFileUpload

    global last_thumbnail_error
    last_thumbnail_error = None
    yt = _service()
    check_channel(yt)
    body = request_body(meta, privacy)
    req = yt.videos().insert(part="snippet,status", body=body,
                                     media_body=MediaFileUpload(str(video), mimetype="video/mp4",
                                                                chunksize=8 * 1024 * 1024, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid = resp["id"]
    cover = cover_for(video)
    if cover and settings()["publish"]["youtube"].get("thumbnail", True):
        # a cover set while YouTube is still processing the video does not reach the channel's Shorts shelf
        # (it shows a video frame instead), so wait for processing to finish first
        try:  # the video is on YouTube now: nothing after this point may fail the upload (a retry would duplicate it)
            done = wait_processed(vid, yt)
        except Exception as e:
            done = False
            print(f"[youtube] could not check processing ({type(e).__name__}: {str(e)[:150]})")
        if not done:
            print(f"[youtube] still processing; if the shelf shows a video frame, run "
                  f"`funmathics upload-short {video.stem} --set-thumbnail` later")
        try:  # custom thumbnails need a verified channel; a refusal must not undo the upload
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(cover), mimetype="image/jpeg")).execute()
            print(f"[youtube] thumbnail set from {cover.name}")
        except Exception as e:
            last_thumbnail_error = f"{type(e).__name__}: {e}"[:400]
            print(f"[youtube] thumbnail not set ({last_thumbnail_error[:200]})")
    return vid, f"https://youtube.com/shorts/{vid}"


def wait_processed(vid: str, yt=None, timeout: float = 900, every: float = 15) -> bool:
    """Wait until YouTube has finished processing an uploaded video (True), or give up after timeout (False)."""
    import time

    yt = yt or _service()
    end = time.time() + timeout
    while True:
        items = yt.videos().list(part="processingDetails,status", id=vid).execute().get("items", [])
        st = (items[0].get("processingDetails") or {}).get("processingStatus") if items else None
        if st in ("succeeded", "failed", "terminated"):
            print(f"[youtube] processing {st}")
            return st == "succeeded"
        if time.time() >= end:
            return False
        print(f"[youtube] processing ({st or 'pending'}), waiting {every:.0f}s ...", flush=True)
        time.sleep(every)


def set_thumbnail(vid: str, cover: Path, yt=None) -> None:
    """Set a cover on a video that is already on the channel (no re-upload)."""
    from googleapiclient.http import MediaFileUpload

    yt = yt or _service()
    yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(cover), mimetype="image/jpeg")).execute()


def set_privacy(vid: str, privacy: str, yt=None) -> dict:
    """Change only the privacy of a video on the channel; every other status setting is sent back unchanged."""
    if MANAGE not in granted_scopes():
        raise SystemExit(f"changing a video's privacy needs the {MANAGE} scope, which this sign-in does not have: "
                         "set publish.youtube.manage_videos: true in funmathics.yaml and run "
                         "`uv run funmathics auth youtube` again (or make it public in YouTube Studio)")
    yt = yt or _service()
    items = yt.videos().list(part="status", id=vid).execute().get("items", [])
    if not items:
        raise RuntimeError(f"video {vid} not found on the authorized channel")
    keep = ("embeddable", "license", "publicStatsViewable", "selfDeclaredMadeForKids", "containsSyntheticMedia")
    status = {k: v for k, v in items[0]["status"].items() if k in keep}
    status["privacyStatus"] = privacy
    return yt.videos().update(part="status", body={"id": vid, "status": status}).execute()["status"]

