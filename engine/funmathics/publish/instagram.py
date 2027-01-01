"""Instagram Reels via the Instagram API with Instagram Login (content publishing).

One-time: in your Meta app (Instagram API -> "Generate access token" for the FunMathics
professional account) copy the token and run `funmathics auth instagram`.
The long-lived token (60 days) is refreshed automatically on every run.
"""
from __future__ import annotations

import getpass
import json
import time
from pathlib import Path

import requests

from .. import captions
from ..config import secret_path, settings
from .state import MaybePosted

TOKEN = "instagram.json"
HOST = "https://graph.instagram.com"


def _ver() -> str:
    return settings()["publish"]["instagram"].get("api_version", "v23.0")


def _load() -> dict:
    p = secret_path(TOKEN)
    if not p.exists():
        raise RuntimeError("Instagram not connected: run `funmathics auth instagram`")
    return json.loads(p.read_text())


def _save(d: dict) -> None:
    p = secret_path(TOKEN)
    p.write_text(json.dumps(d))
    p.chmod(0o600)


def _check(r: requests.Response) -> dict:
    try:
        data = r.json()
    except ValueError:
        r.raise_for_status()
        raise
    if r.status_code >= 400 or "error" in data:
        raise RuntimeError(f"Instagram API error {r.status_code}: {data.get('error', data)}")
    return data


def auth() -> None:
    token = getpass.getpass("Paste the Instagram access token: ").strip()
    try:  # swap a short-lived token for a long-lived one when the app secret is known
        secret = getpass.getpass("Instagram app secret (Enter to skip if the token is already long-lived): ").strip()
        if secret:
            token = _check(requests.get(f"{HOST}/access_token", params={
                "grant_type": "ig_exchange_token", "client_secret": secret, "access_token": token}, timeout=30))["access_token"]
    except RuntimeError as e:
        print("Could not exchange token (continuing with the pasted one):", e)
    me = _check(requests.get(f"{HOST}/{_ver()}/me", params={"fields": "user_id,username", "access_token": token},
                             timeout=30))
    _save({"token": token, "user_id": me["user_id"], "username": me.get("username"), "refreshed": time.time()})
    print(f"Instagram connected: @{me.get('username')}")


def _token() -> dict:
    d = _load()
    if time.time() - d.get("refreshed", 0) > 5 * 86400:  # refresh weekly-ish; tokens live 60 days
        try:
            new = _check(requests.get(f"{HOST}/refresh_access_token", params={
                "grant_type": "ig_refresh_token", "access_token": d["token"]}, timeout=30))
            d.update(token=new["access_token"], refreshed=time.time())
            _save(d)
        except RuntimeError as e:
            print("[instagram] token refresh failed:", e)
    return d


def check_account() -> str:
    """Refuse to post unless the connected account is publish.instagram.account."""
    want = (settings()["publish"]["instagram"].get("account") or "").lstrip("@").lower()
    d = _token()
    me = _check(requests.get(f"{HOST}/{_ver()}/me", params={"fields": "user_id,username", "access_token": d["token"]},
                             timeout=30))
    have = (me.get("username") or "").lower()
    if not want:
        raise SystemExit(f"Connected to Instagram @{have}. Set publish.instagram.account: {have} in funmathics.yaml "
                         "to confirm this is the account to post to.")
    if have != want:
        raise SystemExit(f"Connected Instagram account is @{have}, not @{want}: refusing to post. "
                         "Run `funmathics auth instagram` as the right account.")
    return have


def publishing_room() -> int | None:
    """Posts left in Instagram's rolling 24-hour publishing limit (None if Instagram does not say)."""
    d = _token()
    try:
        data = _check(requests.get(f"{HOST}/{_ver()}/{d['user_id']}/content_publishing_limit",
                                   params={"fields": "quota_usage,config", "access_token": d["token"]}, timeout=30))
        row = (data.get("data") or [{}])[0]
        return int(row["config"]["quota_total"]) - int(row.get("quota_usage", 0))
    except Exception:
        return None


def upload(video: Path, meta: dict) -> tuple[str, str]:
    cfg = settings()["publish"]["instagram"]
    d = _token()
    tok, uid, ver = d["token"], d["user_id"], _ver()
    params = {"media_type": "REELS", "caption": captions.instagram(meta),
              "thumb_offset": str(int(cfg.get("cover_ms", 1500))),    # cover: the opening frame, question big
              "share_to_feed": str(cfg.get("share_to_feed", True)).lower(), "access_token": tok}
    if cfg.get("video_url_base"):
        params["video_url"] = cfg["video_url_base"].rstrip("/") + "/" + video.name
        container = _check(requests.post(f"{HOST}/{ver}/{uid}/media", data=params, timeout=60))
    else:
        params["upload_type"] = "resumable"
        container = _check(requests.post(f"{HOST}/{ver}/{uid}/media", data=params, timeout=60))
        uri = container.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{ver}/{container['id']}"
        size = video.stat().st_size
        with open(video, "rb") as f:
            _check(requests.post(uri, data=f, timeout=600, headers={
                "Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(size)}))
    cid = container["id"]
    for _ in range(90):  # wait for Instagram to process the video (up to ~15 min)
        st = _check(requests.get(f"{HOST}/{ver}/{cid}", params={"fields": "status_code,status",
                                                                "access_token": tok}, timeout=30))
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram processing failed: {st}")
        time.sleep(10)
    else:
        raise RuntimeError("Instagram processing timed out")
    try:
        r = requests.post(f"{HOST}/{ver}/{uid}/media_publish", data={"creation_id": cid, "access_token": tok},
                          timeout=120)
    except requests.RequestException as e:      # no answer: it may have been published anyway
        raise MaybePosted(f"no answer to media_publish ({type(e).__name__}): check the account") from e
    media = _check(r)                           # an error answer means it was not published: safe to retry
    try:
        info = _check(requests.get(f"{HOST}/{ver}/{media['id']}", params={"fields": "permalink", "access_token": tok},
                                   timeout=30))
    except Exception:
        info = {}
    return media["id"], info.get("permalink", "")
