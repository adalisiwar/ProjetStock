# alerts_telegram.py
import os
import requests

"""
Module: alerts_telegram
Purpose: Send photo alerts to a Telegram chat using the Bot API.

Environment variables:
- TELEGRAM_BOT_TOKEN: Bot token from BotFather.
- TELEGRAM_CHAT_ID:   Target chat ID (user, group, or channel).
"""


BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")


def send_telegram_photo(photo_url: str, caption: str) -> bool:
    """Send a photo by URL with a caption to Telegram."""
    if not BOT_TOKEN or not CHAT_ID:
        print("Telegram env missing")
        return False
    api = f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto"
    try:
        r = requests.post(
            api,
            data={"chat_id": CHAT_ID, "caption": caption, "parse_mode": "HTML"},
            params={"photo": photo_url},
            timeout=10,
        )
        ok = r.status_code == 200 and r.json().get("ok")
        if not ok:
            print("Telegram error:", r.text)
        return bool(ok)
    except Exception as e:
        print("Telegram exception:", e)
        return False


def send_telegram_photo_local(local_path: str, caption: str) -> bool:
    """Send a local file photo with a caption to Telegram (no public URL required)."""
    if not BOT_TOKEN or not CHAT_ID:
        print("Telegram env missing")
        return False
    api = f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto"
    try:
        with open(local_path, "rb") as f:
            r = requests.post(
                api,
                data={"chat_id": CHAT_ID, "caption": caption, "parse_mode": "HTML"},
                files={"photo": f},
                timeout=20,
            )
        ok = r.status_code == 200 and r.json().get("ok")
        if not ok:
            print("Telegram error:", r.text)
        return bool(ok)
    except Exception as e:
        print("Telegram exception:", e)
        return False
