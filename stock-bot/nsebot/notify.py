"""Send reports to Telegram. Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID."""
from __future__ import annotations

import os
import sys

import requests

LIMIT = 4000  # Telegram allows 4096 characters per message


def send_telegram(text: str) -> bool:
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("[notify] TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set; skipping",
              file=sys.stderr)
        return False
    chunks, buf = [], ""
    for line in text.splitlines(keepends=True):
        if len(buf) + len(line) > LIMIT:
            chunks.append(buf)
            buf = ""
        buf += line
    chunks.append(buf)
    ok = True
    for chunk in filter(str.strip, chunks):
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          json={"chat_id": chat, "text": f"<pre>{_esc(chunk)}</pre>",
                                "parse_mode": "HTML"}, timeout=20)
        if not r.ok:
            print(f"[notify] Telegram error {r.status_code}: {r.text[:200]}", file=sys.stderr)
            ok = False
    return ok


def send_document(path, caption: str = "") -> bool:
    """Send a file (e.g. the dashboard) to the Telegram chat."""
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("[notify] TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set; skipping",
              file=sys.stderr)
        return False
    with open(path, "rb") as f:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendDocument",
                          data={"chat_id": chat, "caption": caption},
                          files={"document": (os.path.basename(str(path)), f, "text/html")},
                          timeout=60)
    if not r.ok:
        print(f"[notify] Telegram error {r.status_code}: {r.text[:200]}", file=sys.stderr)
    return r.ok


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
