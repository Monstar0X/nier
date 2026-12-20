"""/start (Galaxy-style home), about/help, and the file-sharing side: deep links -> files from the database channel."""
from __future__ import annotations

import asyncio
import logging
import time

from pyrogram import enums
from pyrogram.errors import FloodWait

import autodelete
import config
import prefs
import state
import ui
from helpers import ctx, decode_batch, decode_payload, esc, flood_secs
from store import db
from .router import cb

log = logging.getLogger("start")

HOME = ui.bq(ui.sc("⚡ hey ") + "{mention} ~\n\n" +
             ui.sc("i make the download posts for you: upload an episode to the database channel and i post it "
                   "with quality buttons in the anime's channel and in the main channel.\n\n"
                   "anybody can look around - only the owner can use the controls."), expandable=True)

HELP = ui.bq(
    ui.sc("how it works\n\n"
          "1. add me as admin (post + edit rights) to an anime channel - i add it by myself.\n"
          "2. upload files to the database channel, named like\n") +
    "<code>[S01EP12] overgeared [Hdrip] [Dual].mkv</code>\n" +
    ui.sc("   S = season, EP/E = episode, then the name, the quality (480p 720p 1080p hdrip) and the audio "
          "(dual / multi / sub).\n"
          "3. a minute later the post appears in that channel with the download buttons, and a second one in the main "
          "channel.\n\n"
          "commands\n"
          "/start - home\n/channels - your anime channels\n/post - create or edit custom posts\n"
          "/settings - global settings\n/stats - bot stats\n/broadcast - message every user (reply to a message)\n"
          "/cancel - stop what i'm waiting for"), expandable=True)

ABOUT = ui.bq(ui.sc("◈ auto post maker + file store\n◈ posts: anime channel + main channel\n"
                    "◈ links: private deep links, no leeching\n◈ control: owner only"))


def home_markup():
    rows = [
        [ui.btn("📢 Channels", "chm", raw=False, color=ui.BLUE), ui.btn("⚙️ Settings", "st", raw=False, color=ui.BLUE)],
        [ui.btn("📮 Create Post", "pm", raw=False, color=ui.GREEN), ui.btn("📊 Stats", "stats", raw=False)],
        [ui.btn("ℹ️ About", "about", raw=False), ui.btn("❓ Help", "help", raw=False)],
    ]
    if config.COMMUNITY_LINK:
        rows.append([ui.btn("• ᴏᴜʀ ᴄᴏᴍᴍᴜɴɪᴛʏ •", url=config.COMMUNITY_LINK)])
    return ui.kb(*rows)


def home_text(user) -> str:
    return HOME.replace("{mention}", user.mention if user else "there")


async def on_start(client, message) -> None:
    uid = message.from_user.id
    state.clear(uid)
    if not await db.get("users", uid):
        await db.put("users", uid, {"id": uid, "ts": int(time.time())})
    if len(message.command) > 1:
        await deliver(client, message, message.command[1])
        return
    await ui.send(client, message.chat.id, home_text(message.from_user), home_markup())


@cb("home")
async def cb_home(client, cq, args):
    state.clear(cq.from_user.id)
    await ui.edit(cq.message, home_text(cq.from_user), home_markup())


@cb("about")
async def cb_about(client, cq, args):
    await ui.edit(cq.message, ABOUT, ui.kb([ui.btn("⬅ Back", "home", raw=False)]))


@cb("help")
async def cb_help(client, cq, args):
    await ui.edit(cq.message, HELP, ui.kb([ui.btn("⬅ Back", "home", raw=False)]))


async def on_help(client, message) -> None:
    await ui.send(client, message.chat.id, HELP, ui.kb([ui.btn("🏠 Home", "home", raw=False)]), pic=False)


async def on_about(client, message) -> None:
    await ui.send(client, message.chat.id, ABOUT, ui.kb([ui.btn("🏠 Home", "home", raw=False)]), pic=False)


async def on_cancel(client, message) -> None:
    state.clear(message.from_user.id)
    await message.reply_text(ui.bq(ui.sc("✖️ cancelled.")), reply_markup=ui.kb([ui.btn("🏠 Home", "home", raw=False)]))


# ----------------------------------------------------------------------------------- force-sub
async def missing_fsub(client, uid: int, s: dict) -> list[dict]:
    if config.is_owner(uid):
        return []
    missing = []
    for ch in s["fsub"]:
        try:
            m = await client.get_chat_member(ch["id"], uid)
            if m.status in (enums.ChatMemberStatus.LEFT, enums.ChatMemberStatus.BANNED):
                missing.append(ch)
        except Exception as e:
            name = type(e).__name__
            if name == "UserNotParticipant":
                missing.append(ch)
            else:
                log.debug("fsub check %s: %s", ch["id"], e)   # bot not admin there etc. -> don't lock users out
    return missing


async def _fsub_link(client, ch: dict, s: dict) -> str:
    if ch.get("link"):
        return ch["link"]
    try:
        link = await client.export_chat_invite_link(ch["id"])
    except Exception:
        return ""
    for entry in s["fsub"]:
        if entry["id"] == ch["id"]:
            entry["link"] = link
    await prefs.set_(fsub=s["fsub"])
    return link


# ----------------------------------------------------------------------------------- delivery
async def deliver(client, message, payload: str) -> None:
    uid, chat = message.from_user.id, message.chat.id
    batch = decode_batch(payload)
    if batch:                                   # a season batch: every episode of one quality, in order
        chat_id, season, quality = batch
        eps = [e for e in await db.all("episodes") if e["chat"] == chat_id and e["season"] == season
               and not e.get("batch") and quality in e["files"]]
        ids = [e["files"][quality]["mid"] for e in sorted(eps, key=lambda e: e["episode"])]
    else:
        ids = decode_payload(payload)
    if not ids:
        await message.reply_text(ui.bq(ui.sc("❌ this link is not valid.")))
        return
    s = await prefs.get()
    missing = await missing_fsub(client, uid, s)
    if missing:
        rows = []
        for ch in missing:
            link = await _fsub_link(client, ch, s)
            if link:
                rows.append([ui.btn(f"• Join {ch['title']} •"[:40], url=link)])
        rows.append([ui.btn("♻️ Try Again", url=f"https://t.me/{ctx.bot_username}?start={payload}", raw=False)])
        await message.reply_text(ui.bq(ui.sc(f"⚠️ join the {len(missing)} channel(s) below first, then press try again.")),
                                 reply_markup=ui.kb(*rows))
        return

    try:
        msgs = await client.get_messages(config.DB_CHANNEL, ids)
    except Exception:
        log.exception("get_messages")
        await message.reply_text(ui.bq(ui.sc("⚠️ i couldn't fetch that file. try again later.")))
        return
    msgs = msgs if isinstance(msgs, list) else [msgs]
    sent: list[int] = []
    for m in msgs:
        if not m or m.empty:
            continue
        media = m.document or m.video or m.audio
        caption = None
        if media is not None:
            caption = config.FILE_CAPTION.replace("{filename}", esc(getattr(media, "file_name", "") or ""))
        for attempt in range(2):
            try:
                c = await m.copy(chat, caption=caption, parse_mode=enums.ParseMode.HTML, protect_content=bool(s["protect"]))
                sent.append(c.id)
                break
            except FloodWait as e:
                await asyncio.sleep(flood_secs(e) + 1)
            except Exception:
                log.exception("copy failed")
                break
        await asyncio.sleep(0.1)
    if not sent:
        await message.reply_text(ui.bq(ui.sc("😕 that file no longer exists.")))
        return
    if s["auto_delete"]:
        again = f"https://t.me/{ctx.bot_username}?start={payload}"
        notice = await message.reply_text(ui.bq(ui.sc(
            f"⏳ this file is deleted in {autodelete.fmt(s['del_timer'])}. forward it somewhere safe before then.")))
        await autodelete.schedule(client, chat, sent + [notice.id], s["del_timer"], notice.id, again)
