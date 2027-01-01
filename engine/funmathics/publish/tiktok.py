"""TikTok via the official Content Posting API: drafts sent to the creator's TikTok inbox (Upload), by default.

One-time: create a TikTok developer app (a sandbox is fine) with Login Kit (Desktop) + Content Posting API, register
the redirect URI http://127.0.0.1:8723/callback/ for Desktop, put
{"client_key": ..., "client_secret": ..., "redirect_uri": "http://127.0.0.1:8723/callback/"}
in ~/.config/funmathics/tiktok_app.json and run `funmathics auth tiktok`.

Sign-in follows TikTok's Login Kit for Desktop: PKCE with a hex-encoded SHA-256 challenge, a fresh verifier and
state for every attempt, and a loopback redirect. A one-shot listener on 127.0.0.1 takes the single callback, checks
the state, and swaps the code for tokens at once; the code is never printed, logged or written to disk. Tokens are
stored in tiktok_token.json, created owner-only (0600) from the first byte. Scopes: user.info.basic (to confirm the
account) and video.upload (drafts). Direct posting (video.publish) is not requested.
"""
from __future__ import annotations

import hashlib
import hmac
import http.server
import json
import os
import secrets
import string
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

import requests

from .. import captions
from ..config import secret_path, settings
from .state import MaybePosted

API = "https://open.tiktokapis.com"
AUTHORIZE = "https://www.tiktok.com/v2/auth/authorize/"
APP = "tiktok_app.json"
TOKEN = "tiktok_token.json"
SCOPES = "user.info.basic,video.upload"          # drafts only; user.info.basic confirms the account
UNRESERVED = string.ascii_letters + string.digits + "-._~"
WAIT = 300                                       # seconds to wait for the browser to come back


def _app() -> dict:
    p = secret_path(APP)
    if not p.exists():
        raise RuntimeError(f"Missing {p} - see docs/AUTOMATION.md (TikTok)")
    app = json.loads(p.read_text())
    if not str(app.get("client_key", "")).strip() or not str(app.get("client_secret", "")).strip():
        raise SystemExit(f"Fill in client_key and client_secret in {p} first (from the TikTok sandbox's app page).")
    check_redirect(app.get("redirect_uri", ""))
    return app


def check_redirect(uri: str) -> tuple[str, int, str]:
    """TikTok's Desktop rules: http(s), host localhost or 127.0.0.1, an explicit port, a static path, no query or
    fragment. Returns (host, port, path) for the listener."""
    u = urllib.parse.urlsplit(uri)
    if u.scheme not in ("http", "https") or u.hostname not in ("127.0.0.1", "localhost") or not u.port \
            or u.query or u.fragment or len(uri) >= 512:
        raise RuntimeError("redirect_uri must look like http://127.0.0.1:8723/callback/ (loopback host, explicit "
                           "port, no query) and match the one registered for Desktop in the TikTok app")
    if u.scheme == "https":
        raise RuntimeError("use http:// for the loopback redirect: the local listener has no TLS certificate")
    return u.hostname, u.port, u.path or "/"


def pkce() -> tuple[str, str]:
    """(verifier, challenge): 64 unreserved characters, and the hex SHA-256 TikTok's Desktop flow requires."""
    verifier = "".join(secrets.choice(UNRESERVED) for _ in range(64))
    return verifier, hashlib.sha256(verifier.encode()).hexdigest()


def write_private(path: Path, text: str) -> None:
    """Write a secret file that is owner-only (0600) from creation, swapped in whole."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)                     # in case a umask or ACL widened it
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _save(tok: dict) -> None:
    tok["obtained"] = time.time()
    write_private(secret_path(TOKEN), json.dumps(tok))


def _check(r: requests.Response) -> dict:
    data = r.json()
    err = data.get("error")
    if r.status_code >= 400 or (isinstance(err, dict) and err.get("code") not in (None, "ok")) or (
            isinstance(err, str) and err):
        # error answers carry no tokens; drop any token-looking fields anyway before showing it
        safe = {k: v for k, v in data.items() if "token" not in k}
        raise RuntimeError(f"TikTok API error {r.status_code}: {safe}")
    return data


def wait_for_code(host: str, port: int, path: str, state: str, timeout: float = WAIT) -> str:
    """Listen on host:port for the one OAuth callback. Returns the (decoded) code if the state matches; the
    browser gets a page that never shows the code. Nothing is printed or logged."""
    got: dict = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):               # no access log: the request line holds the code
            pass

        def do_GET(self):
            u = urllib.parse.urlsplit(self.path)
            q = urllib.parse.parse_qs(u.query)
            ok = u.path == path and hmac.compare_digest(q.get("state", [""])[0], state)
            if ok and q.get("code"):
                got["code"] = q["code"][0]
                msg, code = "Signed in. You can close this tab and go back to the terminal.", 200
            elif ok and q.get("error"):
                got["error"] = q["error"][0]
                msg, code = "TikTok sign-in was not completed. Go back to the terminal.", 400
            else:
                msg, code = "Unexpected request.", 400
            body = f"<!DOCTYPE html><meta charset=utf-8><title>FunMathics</title><p>{msg}</p>".encode()
            self.send_response(code)
            for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Cache-Control", "no-store"),
                         ("Referrer-Policy", "no-referrer"), ("Content-Length", str(len(body)))):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.HTTPServer(("127.0.0.1", port), Handler)   # loopback only, whatever the URI host says
    srv.timeout = 1
    end = time.time() + timeout
    try:
        while "code" not in got and "error" not in got and time.time() < end:
            srv.handle_request()
    finally:
        srv.server_close()
    if "error" in got:
        raise SystemExit(f"TikTok sign-in failed: {got['error']}")
    if "code" not in got:
        raise SystemExit("No sign-in came back in time. Run `funmathics auth tiktok` again.")
    return got["code"]


def authorize_url(app: dict, state: str, challenge: str) -> str:
    return AUTHORIZE + "?" + urllib.parse.urlencode({
        "client_key": app["client_key"], "scope": SCOPES, "response_type": "code",
        "redirect_uri": app["redirect_uri"], "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})


def exchange(app: dict, code: str, verifier: str) -> dict:
    return _check(requests.post(f"{API}/v2/oauth/token/", timeout=30, data={
        "client_key": app["client_key"], "client_secret": app["client_secret"], "code": code,
        "grant_type": "authorization_code", "redirect_uri": app["redirect_uri"], "code_verifier": verifier}))


def auth(open_browser=webbrowser.open) -> None:
    app = _app()
    host, port, path = check_redirect(app["redirect_uri"])
    verifier, challenge = pkce()
    state = secrets.token_urlsafe(24)
    url = authorize_url(app, state, challenge)
    print("Opening TikTok in your browser. Sign in as the Science from the Basics account (a sandbox target user)\n"
          f"and approve: {SCOPES.replace(',', ', ')}. If no browser opens, open this address yourself:\n\n{url}\n")
    print(f"Waiting up to {WAIT // 60} minutes for TikTok to send you back to {app['redirect_uri']} ...")
    threading.Timer(0.5, open_browser, args=(url,)).start()
    code = wait_for_code(host, port, path, state)
    tok = exchange(app, code, verifier)
    del code
    granted = set((tok.get("scope") or "").split(","))
    _save(tok)
    print(f"TikTok connected. Granted scopes: {', '.join(sorted(granted)) or '(none reported)'}")
    if "video.upload" not in granted:
        print("Warning: video.upload was not granted, so uploads will fail. Check the app's Content Posting API setup.")


def _token() -> str:
    p = secret_path(TOKEN)
    if not p.exists():
        raise RuntimeError("TikTok not connected: run `funmathics auth tiktok`")
    tok = json.loads(p.read_text())
    if time.time() > tok["obtained"] + tok.get("expires_in", 7200) - 600:   # access tokens last 2 hours
        app = _app()
        new = _check(requests.post(f"{API}/v2/oauth/token/", timeout=30, data={
            "client_key": app["client_key"], "client_secret": app["client_secret"],
            "grant_type": "refresh_token", "refresh_token": tok["refresh_token"]}))
        _save(new)                                # the refresh token rotates: keep the new one
        tok = new
    return tok["access_token"]


def _post(path: str, token: str, body: dict) -> dict:
    return _check(requests.post(f"{API}{path}", json=body, timeout=60, headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"}))["data"]


def check_account() -> str:
    """Refuse to post unless the connected account's display name is publish.tiktok.account."""
    want = (settings()["publish"]["tiktok"].get("account") or "").strip()
    r = requests.get(f"{API}/v2/user/info/", params={"fields": "open_id,display_name"}, timeout=30,
                     headers={"Authorization": f"Bearer {_token()}"})
    have = (_check(r).get("data", {}).get("user") or {}).get("display_name", "")
    if not want:
        raise SystemExit(f"Connected to TikTok as {have!r}. Set publish.tiktok.account: {have!r} in funmathics.yaml "
                         "to confirm this is the account to post to.")
    if have.strip().lower() != want.lower():
        raise SystemExit(f"Connected TikTok account is {have!r}, not {want!r}: refusing to post. "
                         "Run `funmathics auth tiktok` as the right account.")
    return have


def upload(video: Path, meta: dict) -> tuple[str, str]:
    cfg = settings()["publish"]["tiktok"]
    token = _token()
    size = video.stat().st_size
    source = {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size, "total_chunk_count": 1}
    if cfg.get("mode", "inbox") == "inbox":
        init = _post("/v2/post/publish/inbox/video/init/", token, {"source_info": source})
    elif "video.publish" not in SCOPES:
        raise RuntimeError("publish.tiktok.mode is 'direct', but sign-in asks only for drafts (video.upload). "
                           "Set mode: inbox, or add video.publish to SCOPES and sign in again.")
    else:
        creator = _post("/v2/post/publish/creator_info/query/", token, {})
        options = creator.get("privacy_level_options", [])
        want = cfg.get("privacy", "auto")
        privacy = ("PUBLIC_TO_EVERYONE" if "PUBLIC_TO_EVERYONE" in options else "SELF_ONLY") if want == "auto" else want
        init = _post("/v2/post/publish/video/init/", token, {
            "post_info": {"title": captions.tiktok(meta), "privacy_level": privacy,
                          "disable_duet": False, "disable_comment": False, "disable_stitch": False,
                          "video_cover_timestamp_ms": int(cfg.get("cover_ms", 1500)), "is_aigc": bool(cfg.get("is_aigc", True))},
            "source_info": source})
    with open(video, "rb") as f:
        r = requests.put(init["upload_url"], data=f, timeout=600, headers={
            "Content-Type": "video/mp4", "Content-Length": str(size), "Content-Range": f"bytes 0-{size - 1}/{size}"})
    if r.status_code >= 300:
        raise RuntimeError(f"TikTok upload failed {r.status_code}: {r.text[:300]}")
    pid = init["publish_id"]
    # the file is with TikTok now: from here an unclear outcome must not be retried (it could post twice)
    for _ in range(60):
        try:
            st = _post("/v2/post/publish/status/fetch/", token, {"publish_id": pid})
        except Exception as e:
            raise MaybePosted(f"could not read the post status ({type(e).__name__}): check the TikTok app") from e
        status = st.get("status")
        if status in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"):
            ids = st.get("publicaly_available_post_id") or []
            return pid, (f"https://www.tiktok.com/video/{ids[0]}" if ids else status.lower())
        if status == "FAILED":
            raise RuntimeError(f"TikTok publish failed: {st.get('fail_reason')}")
        time.sleep(10)
    raise MaybePosted("TikTok was still processing after 10 minutes: check the TikTok app")
