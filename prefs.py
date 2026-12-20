"""Global settings (one document) and the channel repository."""
from __future__ import annotations

import time

import config
from store import db

DEFAULTS: dict = {
    "auto_post": True,          # post automatically when files arrive in the database channel
    "main_post": True,          # also post to the main channel
    "delay": config.POST_DELAY,  # seconds to wait for the other qualities
    "sequence": True,           # publish in order: S01 1,2,3 … S02 1,2,3 … (waits until uploads pause)
    "batch": False,             # ON: one post per season with "01-12" + batch buttons; OFF: one post per episode
    "same_thumb": False,        # main-channel post uses the same thumbnail as the channel post
    "thumb_style": "wide",      # wide (16:9) | banner | poster - which AniList image is used
    "sticker_on": True,
    "sticker": config.STICKER,
    "sticker_where": "both",    # both | channel | main
    "per_row": 2,               # quality buttons per row
    "show_size": True,          # "720p • 142 MB"
    "btn_color": "",            # "", blue, green, red
    "main_btn": "📥 Download Now",
    "community": config.COMMUNITY,
    "community_link": config.COMMUNITY_LINK,
    "thumb": "",                # default thumbnail (channel posts)
    "main_thumb": "",           # default thumbnail (main posts)
    "caption": "",              # default caption templates ("" = built-in)
    "main_caption": "",
    "protect": False,           # files can't be forwarded / saved
    "auto_delete": False,
    "del_timer": 600,
    "notify": True,             # tell the owner when a post was made
    "fsub": [],                 # [{"id":..,"title":..}] force-subscribe channels
}


async def get() -> dict:
    doc = await db.get("settings", "global") or {}
    out = dict(DEFAULTS)
    out.update(doc)
    return out


async def set_(**kw) -> dict:
    doc = await db.update("settings", "global", kw)
    out = dict(DEFAULTS)
    out.update(doc)
    return out


# ---------------------------------------------------------------- channels
def new_channel(chat_id: int, title: str, username: str = "") -> dict:
    return {
        "id": chat_id, "title": title, "username": username or "", "link": "", "invite": "",
        "thumb": "", "main_thumb": "", "caption": "", "main_caption": "",
        "title_override": "", "genres_override": [], "aliases": [],
        "auto": True, "main_post": True, "same_thumb": False, "meta": {}, "meta_ts": 0, "added": int(time.time()),
    }


async def get_channel(chat_id: int | str) -> dict | None:
    ch = await db.get("channels", chat_id)
    if ch:
        base = new_channel(int(chat_id), ch.get("title", ""))
        base.update(ch)
        return base
    return None


async def all_channels() -> list[dict]:
    out = []
    for ch in await db.all("channels"):
        base = new_channel(int(ch["id"]), ch.get("title", ""))
        base.update(ch)
        out.append(base)
    return sorted(out, key=lambda c: (c.get("title") or "").lower())


async def save_channel(ch: dict) -> None:
    await db.put("channels", ch["id"], ch)


async def update_channel(chat_id: int, **kw) -> dict | None:
    ch = await get_channel(chat_id)
    if not ch:
        return None
    ch.update(kw)
    await save_channel(ch)
    return ch


async def remove_channel(chat_id: int) -> None:
    await db.delete("channels", chat_id)
