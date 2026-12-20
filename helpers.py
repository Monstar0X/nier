"""Small shared helpers: deep links, sizes, owner checks, forwarded-chat detection."""
from __future__ import annotations

import base64
import html
import time

import config


class Ctx:
    """runtime facts filled in at start-up"""
    bot_id = 0
    bot_username = ""
    started = time.time()


ctx = Ctx()


# ---- deep links (same payload format as the Galaxy file-sharing bot, so old links keep working) ----
def _b64e(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode("ascii")).decode("ascii").strip("=")


def _b64d(s: str) -> str:
    s = s.strip("=")
    return base64.urlsafe_b64decode((s + "=" * (-len(s) % 4)).encode("ascii")).decode("ascii")


def encode_payload(msg_id: int, db_channel: int | None = None) -> str:
    return _b64e(f"get-{msg_id * abs(db_channel or config.DB_CHANNEL)}")


def decode_payload(payload: str, db_channel: int | None = None) -> list[int]:
    """-> list of db-channel message ids ([] when the payload is not ours)"""
    base = abs(db_channel or config.DB_CHANNEL)
    try:
        parts = _b64d(payload).split("-")
        if parts[0] != "get":
            return []
        if len(parts) == 2:
            return [int(parts[1]) // base]
        if len(parts) == 3:
            a, b = int(parts[1]) // base, int(parts[2]) // base
            if abs(a - b) > 200:
                return []
            return list(range(a, b + 1)) if a <= b else list(range(a, b - 1, -1))
    except Exception:
        pass
    return []


def encode_batch(chat_id: int, season: int, quality: str) -> str:
    return _b64e(f"bat-{abs(chat_id)}-{season}-{quality}")


def decode_batch(payload: str):
    """-> (channel_id, season, quality) or None"""
    try:
        p = _b64d(payload).split("-")
        if len(p) == 4 and p[0] == "bat":
            return -int(p[1]), int(p[2]), p[3]
    except Exception:
        pass
    return None


def batch_link(chat_id: int, season: int, quality: str) -> str:
    return f"https://t.me/{ctx.bot_username}?start={encode_batch(chat_id, season, quality)}"


def deep_link(msg_id: int) -> str:
    return f"https://t.me/{ctx.bot_username}?start={encode_payload(msg_id)}"


def human_size(n: int | None) -> str:
    if not n:
        return ""
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit in ("B", "KB") else f"{size:.1f}".rstrip("0").rstrip(".") + f" {unit}"
        size /= 1024
    return ""


def uptime(seconds: float) -> str:
    seconds = int(seconds)
    d, r = divmod(seconds, 86400)
    h, r = divmod(r, 3600)
    m, s = divmod(r, 60)
    return (f"{d}d " if d else "") + f"{h}h {m}m {s}s"


def esc(s: str) -> str:
    return html.escape(str(s or ""))


def forwarded_chat(message):
    """channel a message was forwarded from - works with both old and new pyrogram/kurigram layouts"""
    origin = getattr(message, "forward_origin", None)
    chat = getattr(origin, "chat", None) if origin else None
    return chat or getattr(message, "forward_from_chat", None)


def parse_chat_ref(text: str):
    """-1001234 / @name / t.me/name / t.me/c/123/4  ->  value for get_chat(), or None"""
    import re

    parts = (text or "").split()
    if len(parts) != 1:
        return None
    t = parts[0]
    if re.fullmatch(r"-\d{5,}", t):
        return int(t)
    m = re.match(r"^(?:https?://)?(?:t|telegram)\.me/c/(\d+)", t, re.I)
    if m:
        return int("-100" + m.group(1))
    m = re.match(r"^(?:https?://)?(?:t|telegram)\.me/([A-Za-z]\w{3,})", t, re.I)
    if m and m.group(1).lower() not in ("joinchat", "addlist", "s", "c"):
        return m.group(1)
    m = re.fullmatch(r"@([A-Za-z]\w{3,})", t)
    return m.group(1) if m else None


def flood_secs(e) -> int:
    """seconds to wait from a FloodWait (the attribute is .value in new builds, .x in old ones)"""
    return int(getattr(e, "value", None) or getattr(e, "x", None) or 5)
