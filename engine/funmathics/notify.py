"""Send finished videos / publish results to yourself on WhatsApp via wacli (https://wacli.sh).

Configure in funmathics.yaml -> notify.whatsapp. `to: me` resolves to the WhatsApp account
wacli is linked to (your own "message yourself" chat). Requires `wacli auth` once per Mac.
"""
from __future__ import annotations

import fcntl
import json
import shutil
import subprocess
import time
from functools import lru_cache
from pathlib import Path

from .config import settings

SEND_LOCK = Path.home() / ".cache" / "funmathics" / "whatsapp-send.lock"


def _cfg() -> dict:
    return (settings().get("notify") or {}).get("whatsapp") or {}


@lru_cache
def _me() -> str | None:
    try:
        out = subprocess.run(["wacli", "doctor", "--json"], capture_output=True, text=True, timeout=60).stdout
        data = json.loads(out)
        return (data.get("data") or data).get("linked_jid")
    except Exception:  # noqa: BLE001
        out = subprocess.run(["wacli", "doctor"], capture_output=True, text=True, timeout=60).stdout
        for line in out.splitlines():
            if line.startswith("LINKED_JID"):
                return line.split()[-1]
    return None


def _target() -> str | None:
    cfg = _cfg()
    if not cfg.get("enabled") or not shutil.which("wacli"):
        return None
    to = cfg.get("to", "me")
    return _me() if to == "me" else to


def _self_flag(to: str) -> list[str]:
    # wacli refuses the linked account itself unless asked explicitly ("Message yourself" chat)
    return ["--allow-self"] if to == _me() else []


def send_video(path: Path, caption: str) -> bool:
    to = _target()
    if not to or path.stat().st_size > 95 * 1024 * 1024:
        return False
    # one upload at a time across every process (parallel renders finish together, and parallel uploads
    # time out), and a few tries, since an upload can still time out on its own
    SEND_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(SEND_LOCK, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for attempt in range(3):
            r = subprocess.run(["wacli", "send", "file", "--to", to, "--file", str(path), "--as", "video",
                                "--caption", caption, "--lock-wait", "30m", "--timeout", "20m"], capture_output=True, text=True,
                               timeout=2400)
            if r.returncode == 0:
                return True
            print(f"[notify] WhatsApp send failed (try {attempt + 1}): {r.stderr.strip()[:300]}", flush=True)
            time.sleep(20)
    return False


def send_audio(path: Path) -> bool:
    """Send an audio file (plays inline in WhatsApp)."""
    to = _target()
    if not to:
        return False
    r = subprocess.run(["wacli", "send", "file", "--to", to, "--file", str(path), "--as", "audio",
                        "--lock-wait", "30m", "--timeout", "20m"], capture_output=True, text=True, timeout=2400)
    if r.returncode:
        print(f"[notify] audio send failed: {r.stderr.strip()[:300]}")
    return r.returncode == 0


def send_text(text: str) -> bool:
    to = _target()
    if not to:
        return False
    r = subprocess.run(["wacli", "send", "text", "--to", to, "--message", text, "--lock-wait", "30m", "--timeout", "20m", *_self_flag(to)],
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        print(f"[notify] WhatsApp send failed: {r.stderr.strip()[:300]}")
    return r.returncode == 0
