"""Database-channel uploads -> grouped per episode -> posts in the anime channel + the main channel."""
from __future__ import annotations

import asyncio
import io
import logging
import time

from pyrogram import enums
from pyrogram.errors import FloodWait, MessageIdInvalid, MessageNotModified

import anilist
import captions
import config
import parser as fp
import prefs
import ui
from helpers import deep_link, esc, flood_secs, human_size
from store import db

log = logging.getLogger("pipeline")
_LOCKS: dict[str, asyncio.Lock] = {}
_TIMERS: dict[str, asyncio.Task] = {}
CAPTION_MAX = 1024


def _lock(key: str) -> asyncio.Lock:
    return _LOCKS.setdefault(key, asyncio.Lock())


# ------------------------------------------------------------------ owner notifications
async def notify(client, text: str, markup=None, *, always: bool = True) -> None:
    if not always and not (await prefs.get())["notify"]:
        return
    for uid in config.OWNER_IDS:
        try:
            await client.send_message(uid, text, reply_markup=markup)
        except Exception as e:
            log.debug("cannot message owner %s: %s", uid, e)


# ------------------------------------------------------------------ database channel handler
async def on_db_file(client, message) -> None:
    media = message.document or message.video
    if media is None:
        return
    name = getattr(media, "file_name", None) or (message.caption or "").split("\n")[0]
    size = getattr(media, "file_size", 0) or 0
    parsed = fp.parse_filename(name or "")
    if not parsed or not parsed.quality:
        why = "couldn't find season/episode" if not parsed else "couldn't find the quality (480p / 720p / 1080p / HDRip)"
        await notify(client, ui.bq(ui.sc("⚠️ skipped a file in the database channel: ") + why + "\n" +
                                   f"<code>{esc(name or '(no name)')}</code>\n" +
                                   ui.sc("name it like  [S01EP12] name [720p] [Dual].mkv")))
        return
    ch = fp.match_channel(parsed.title, await prefs.all_channels())
    if ch is None:
        await db.put("pending", message.id, {"mid": message.id, "title": parsed.title, "season": parsed.season,
                                             "episode": parsed.episode, "quality": parsed.quality,
                                             "audio": parsed.audio, "size": size, "name": name})
        chans = await prefs.all_channels()
        markup, _, _ = ui.channel_picker(chans, 0, f"um:{message.id}", f"ump:{message.id}", f"umx:{message.id}",
                                          back_label="🚫 Ignore")
        await notify(client, ui.bq(ui.sc("❓ no channel matches this upload:\n") + f"<code>{esc(name)}</code>\n" +
                                   ui.sc("title: ") + f"<b>{esc(parsed.title)}</b>\n\n" +
                                   ui.sc("pick its channel (i'll remember this name) or ignore it.")), markup)
        return
    await register_file(client, ch, parsed.season, parsed.episode, parsed.quality, parsed.audio, message.id, size, name)


async def assign_pending(client, mid: int, chat_id: int) -> str:
    p = await db.get("pending", mid)
    ch = await prefs.get_channel(chat_id)
    if not p or not ch:
        return "That upload is no longer pending."
    alias = fp.clean_title(p["title"])
    if alias and fp.norm(alias) != fp.norm(ch["title"]) and alias not in ch["aliases"]:
        ch["aliases"].append(alias)
        await prefs.save_channel(ch)
    await db.delete("pending", mid)
    await register_file(client, ch, p["season"], p["episode"], p["quality"], p["audio"], p["mid"], p["size"], p["name"])
    return f"Assigned to {ch['title']}"


# ------------------------------------------------------------------ grouping
def ep_key(chat_id: int, season: int, episode: int) -> str:
    return f"{chat_id}:{season}:{episode}"


async def register_file(client, ch: dict, season: int, episode: int, quality: str, audio: str,
                        mid: int, size: int, name: str) -> None:
    key = ep_key(ch["id"], season, episode)
    async with _lock(key):
        doc = await db.get("episodes", key) or {"key": key, "chat": ch["id"], "season": season, "episode": episode,
                                               "files": {}, "audio": "", "post": None, "main": None, "retries": 0}
        doc["files"][quality] = {"mid": mid, "size": size, "name": name}
        doc["audio"] = fp.merge_audio(doc.get("audio"), audio)
        doc["dirty"] = True
        doc["ts"] = int(time.time())
        await db.put("episodes", key, doc)
    log.info("file registered: %s S%02dE%02d %s", ch["title"], season, episode, quality)
    await schedule(client, key)


async def schedule(client, key: str, delay: int | None = None) -> None:
    s = await prefs.get()
    doc = await db.get("episodes", key)
    ch = await prefs.get_channel(doc["chat"]) if doc else None
    if not doc or not ch or not s["auto_post"] or not ch["auto"]:
        return
    old = _TIMERS.pop(key, None)
    if old:
        old.cancel()
    wait = s["delay"] if delay is None else delay
    _TIMERS[key] = asyncio.create_task(_timer(client, key, wait))


async def _timer(client, key: str, wait: int) -> None:
    try:
        await asyncio.sleep(wait)
        _TIMERS.pop(key, None)
        await publish_episode(client, key)
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("publish failed for %s", key)


async def resume(client) -> None:
    """after a restart: episodes that still have unpublished changes"""
    for doc in await db.all("episodes"):
        if doc.get("dirty"):
            await schedule(client, doc["key"], delay=5)


# ------------------------------------------------------------------ building the post
async def ensure_meta(ch: dict) -> dict:
    now = time.time()
    stale = (now - ch.get("meta_ts", 0)) > (7 * 86400 if ch.get("meta") else 6 * 3600)
    if stale:
        meta = await anilist.lookup(ch.get("title_override") or ch["title"])
        ch["meta"] = meta or {}
        ch["meta_ts"] = int(now)
        await prefs.save_channel(ch)
    return ch


async def refresh_info(client, ch: dict) -> dict:
    """re-read the channel's name / username from Telegram (best effort)"""
    try:
        chat = await client.get_chat(ch["id"])
        changed = False
        if chat.title and chat.title != ch["title"]:
            ch["title"], ch["meta_ts"], changed = chat.title, 0, True
        if (chat.username or "") != ch.get("username", ""):
            ch["username"], changed = chat.username or "", True
        if changed:
            await prefs.save_channel(ch)
    except Exception as e:
        log.debug("refresh_info %s: %s", ch["id"], e)
    return ch


def display_title(ch: dict) -> str:
    return ch.get("title_override") or fp.clean_title(ch["title"]) or ch["title"]


def genres_text(ch: dict) -> str:
    g = ch.get("genres_override") or (ch.get("meta") or {}).get("genres") or []
    return ", ".join(g[:4])


def build_ctx(ch: dict, doc: dict, s: dict) -> dict:
    return {"title": display_title(ch), "season": captions.two(doc["season"]), "episode": captions.two(doc["episode"]),
            "audio": fp.audio_label(doc.get("audio")), "genres": genres_text(ch),
            "community": captions.community_html(s["community"], s["community_link"]),
            "channel": ch["title"], "quality": ""}


def build_markup(doc: dict, s: dict):
    btns = []
    for q in sorted(doc["files"], key=fp.quality_sort_key):
        f = doc["files"][q]
        label = fp.quality_label(q)
        if s["show_size"] and f.get("size"):
            label += f" • {human_size(f['size'])}"
        btns.append(ui.btn(label, url=deep_link(f["mid"]), color=s["btn_color"]))
    per = max(1, min(4, int(s["per_row"])))
    return ui.kb(*[btns[i:i + per] for i in range(0, len(btns), per)])


async def channel_link(client, ch: dict) -> str:
    if ch.get("link"):
        return ch["link"]
    if ch.get("username"):
        return f"https://t.me/{ch['username']}"
    if ch.get("invite"):
        return ch["invite"]
    try:
        link = await client.export_chat_invite_link(ch["id"])
        ch["invite"] = link
        await prefs.save_channel(ch)
        return link
    except Exception as e:
        log.warning("no invite link for %s: %s", ch["title"], e)
        return ""


async def resolve_photo(ref, fallbacks: list):
    """first usable image from [ref, *fallbacks] -> file_id str / BytesIO / None.  refs are file_ids or http urls"""
    for r in [ref, *fallbacks]:
        if not r:
            continue
        if not str(r).startswith("http"):
            return r
        data = await anilist.fetch_image(r)
        if data:
            bio = io.BytesIO(data)
            bio.name = "thumb.jpg"
            return bio
    return None


async def send_post(client, chat_id: int, photo, caption: str, markup) -> dict:
    """-> {"mid": message that carries the buttons, "kind": "photo"|"text"}"""
    async def go():
        if photo is not None and len(caption) <= CAPTION_MAX:
            m = await client.send_photo(chat_id, photo, caption=caption, reply_markup=markup, parse_mode=enums.ParseMode.HTML)
            return {"mid": m.id, "kind": "photo"}
        if photo is not None:                       # caption too long: photo first, text + buttons after it
            if hasattr(photo, "seek"):
                photo.seek(0)
            await client.send_photo(chat_id, photo)
        m = await client.send_message(chat_id, caption, reply_markup=markup, parse_mode=enums.ParseMode.HTML)
        return {"mid": m.id, "kind": "text"}

    try:
        return await go()
    except FloodWait as e:
        await asyncio.sleep(flood_secs(e) + 1)
        return await go()


async def edit_post(client, chat_id: int, post: dict, caption: str, markup) -> bool:
    """False when the old message is gone (caller sends a fresh one)"""
    try:
        if post["kind"] == "photo":
            await client.edit_message_caption(chat_id, post["mid"], caption, parse_mode=enums.ParseMode.HTML, reply_markup=markup)
        else:
            await client.edit_message_text(chat_id, post["mid"], caption, parse_mode=enums.ParseMode.HTML, reply_markup=markup)
        return True
    except MessageNotModified:
        try:
            await client.edit_message_reply_markup(chat_id, post["mid"], markup)
        except MessageNotModified:
            pass
        return True
    except MessageIdInvalid:
        return False


async def record_post(chat_id: int, mid: int, kind: str, preview: str, source: str = "auto") -> None:
    await db.put("posts", f"{chat_id}:{mid}", {"chat": chat_id, "mid": mid, "kind": kind, "source": source,
                                               "preview": preview[:60], "ts": int(time.time())})


# ------------------------------------------------------------------ publish
async def publish_episode(client, key: str) -> None:
    async with _lock(key):
        doc = await db.get("episodes", key)
        if not doc or not doc.get("dirty"):
            return
        ch = await prefs.get_channel(doc["chat"])
        if not ch:
            return
        s = await prefs.get()
        try:
            ch = await refresh_info(client, ch)
            ch = await ensure_meta(ch)
            cx = build_ctx(ch, doc, s)
            meta = ch.get("meta") or {}
            first_post = not doc.get("post")

            # ---- the post in the anime's own channel
            text = captions.render(ch["caption"] or s["caption"] or captions.DEFAULT_POST, cx)
            markup = build_markup(doc, s)
            if doc.get("post"):
                if not await edit_post(client, ch["id"], doc["post"], text, markup):
                    doc["post"] = None
            if not doc.get("post"):
                photo = await resolve_photo(ch["thumb"], [meta.get("cover"), s["thumb"], config.DEFAULT_THUMB])
                doc["post"] = await send_post(client, ch["id"], photo, text, markup)
                await record_post(ch["id"], doc["post"]["mid"], doc["post"]["kind"], f"{cx['title']} S{cx['season']}E{cx['episode']}")

            # ---- the post in the main channel (once per episode)
            if config.MAIN_CHANNEL and s["main_post"] and ch["main_post"] and not doc.get("main"):
                link = await channel_link(client, ch)
                mtext = captions.render(ch["main_caption"] or s["main_caption"] or captions.DEFAULT_MAIN, cx)
                mmarkup = ui.kb([ui.btn(s["main_btn"], url=link, color=s["btn_color"])]) if link else None
                photo = await resolve_photo(ch["main_thumb"], [meta.get("banner"), meta.get("cover"),
                                                               s["main_thumb"], config.DEFAULT_MAIN_THUMB])
                doc["main"] = await send_post(client, config.MAIN_CHANNEL, photo, mtext, mmarkup)

            doc["dirty"], doc["retries"] = False, 0
            await db.put("episodes", key, doc)
        except Exception as e:
            log.exception("publish %s", key)
            doc["retries"] = doc.get("retries", 0) + 1
            await db.put("episodes", key, doc)
            if doc["retries"] < 3:
                await schedule(client, key, delay=120)
            await notify(client, ui.bq(ui.sc("❌ couldn't post ") + f"<b>{esc(ch['title'])}</b> S{doc['season']:02d}E{doc['episode']:02d}\n"
                                       f"<code>{esc(str(e)[:200])}</code>\n" +
                                       ui.sc("check that i'm an admin there with post + edit rights. ")
                                       + (ui.sc("retrying in 2 minutes.") if doc["retries"] < 3 else ui.sc("gave up after 3 tries."))))
            return
        if first_post:
            await notify(client, ui.bq(ui.sc("✅ posted ") + f"<b>{esc(cx['title'])}</b> S{cx['season']}E{cx['episode']}\n" +
                                       ui.sc("qualities: ") + ", ".join(fp.quality_label(q) for q in sorted(doc["files"], key=fp.quality_sort_key))),
                         always=False)
