# alerts_telegram.py
import html
import logging
import os
import requests

"""
Module: alerts_telegram
Purpose: Send photo alerts to a Telegram chat using the Bot API.

Environment variables (read dynamically on each call so a .env
change + process reload is enough, no stale import-time values):
- TELEGRAM_BOT_TOKEN: Bot token from BotFather.
- TELEGRAM_CHAT_ID:   Target chat ID (user, group, or channel).

Callers may also pass chat_id explicitly (e.g. SiteConfig.telegram_chat_id
from the Settings UI). Explicit value wins, env is the fallback.
"""

logger = logging.getLogger(__name__)


def _get_token() -> str:
    return (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()


def _resolve_chat_id(chat_id=None) -> str:
    if chat_id is not None and str(chat_id).strip():
        return str(chat_id).strip()
    return (os.getenv("TELEGRAM_CHAT_ID") or "").strip()


def _safe_caption(caption: str) -> str:
    # We send with parse_mode=HTML, so escape user-controlled text.
    # Telegram caps captions at 1024 chars.
    escaped_parts = []
    escaped_length = 0
    truncated = False
    for character in caption or "":
        escaped_character = html.escape(character, quote=False)
        if escaped_length + len(escaped_character) > 1024:
            truncated = True
            break
        escaped_parts.append(escaped_character)
        escaped_length += len(escaped_character)
    if truncated:
        while escaped_length + 1 > 1024:
            escaped_length -= len(escaped_parts.pop())
        escaped_parts.append("…")
    return "".join(escaped_parts)


def send_telegram_photo(photo_url: str, caption: str, chat_id=None) -> bool:
    """Send a photo by URL with a caption to Telegram."""
    token = _get_token()
    target = _resolve_chat_id(chat_id)
    if not token or not target:
        logger.warning("Telegram skipped: missing BOT_TOKEN or CHAT_ID")
        return False
    api = f"https://api.telegram.org/bot{token}/sendPhoto"
    try:
        r = requests.post(
            api,
            data={"chat_id": target, "photo": photo_url, "caption": _safe_caption(caption), "parse_mode": "HTML"},
            timeout=10,
        )
        try:
            body = r.json()
        except Exception:
            body = {"raw": r.text[:500]}
        ok = r.status_code == 200 and bool(body.get("ok"))
        if not ok:
            logger.warning("Telegram sendPhoto by URL failed: %s %s", r.status_code, r.text[:500])
        return ok
    except Exception as e:
        logger.exception("Telegram exception (URL): %s", e)
        return False


def send_telegram_photo_local(local_path: str, caption: str, chat_id=None) -> bool:
    """Send a local file photo with a caption to Telegram (no public URL required)."""
    token = _get_token()
    target = _resolve_chat_id(chat_id)
    if not token or not target:
        logger.warning("Telegram skipped: missing BOT_TOKEN or CHAT_ID")
        return False
    api = f"https://api.telegram.org/bot{token}/sendPhoto"
    try:
        with open(local_path, "rb") as f:
            r = requests.post(
                api,
                data={"chat_id": target, "caption": _safe_caption(caption), "parse_mode": "HTML"},
                files={"photo": f},
                timeout=20,
            )
        try:
            body = r.json()
        except Exception:
            body = {"raw": r.text[:500]}
        ok = r.status_code == 200 and bool(body.get("ok"))
        if not ok:
            logger.warning("Telegram sendPhoto local failed: %s %s", r.status_code, r.text[:500])
        return bool(ok)
    except Exception as e:
        logger.exception("Telegram exception (local): %s", e)
        return False
