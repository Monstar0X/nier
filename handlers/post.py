"""Custom posts: /post  ->  Create Post / Edit Posts.

Compose: pick a channel, send one or many messages (anything Telegram has), give each its own URL buttons / silent flag,
preview, send.  Edit: change the text, the buttons, or delete a post the bot made."""
from __future__ import annotations

import asyncio
import logging

from pyrogram import enums

import pipeline
import prefs
import state
import ui
import urlbuttons
from helpers import esc, flood_secs
from store import db
from .router import cb, inp

log = logging.getLogger("post")

INTRO = ui.bq(ui.sc("📮 here you can create rich posts and edit posts.\n"
                    "text, photo, video, sticker, voice, poll… anything goes - with your own url buttons."))
URL_HELP = (
    "Send me a list of URL buttons for the message. Please use this format:\n"
    "Button text 1 - http://www.example.com/\n"
    "Button text 2 - http://www.example2.com/\n\n\n"
    "You can also pass an optional button color:\n"
    "Button text 1 - http://www.example.com/ - style:green\n"
    "Button text 2 - http://www.example2.com/ - style:blue\n"
    "Button text 3 - http://www.example3.com/ - style:red\n\n\n"
    "Use | to add up to three buttons in one row. Example:\n"
    "Button text 1 - http://www.example.com/ | Button text 2 - http://www.example2.com/\n"
    "Button text 3 - http://www.example3.com/ - style:red\n\n\n"
    "Choose 'Cancel' to back to creating of the post.")


def rows_markup(rows: list[list[dict]], extra: list | None = None):
    kbrows = [[ui.btn(b["t"], url=b["u"], color=b["s"]) for b in row] for row in rows]
    kbrows += extra or []
    return ui.kb(*kbrows) if kbrows else None


def item_markup(item: dict):
    """what the owner sees under each message while composing: its url buttons + the controls"""
    mid = item["mid"]
    ctl = []
    if item["rows"]:
        ctl.append([ui.btn("✏️ Edit URL Buttons", f"ib:au:{mid}", raw=False), ui.btn("🧹 Delete URL Buttons", f"ib:du:{mid}", raw=False, color=ui.RED)])
    else:
        ctl.append([ui.btn("➕ Add URL Buttons", f"ib:au:{mid}", raw=False, color=ui.BLUE)])
    sil = "🔔 Notify: OFF" if item["silent"] else "🔕 Send Silently"
    ctl.append([ui.btn(sil, f"ib:sil:{mid}", raw=False)])
    ctl.append([ui.btn("🗑 Delete Message", f"ib:rm:{mid}", raw=False, color=ui.RED)])
    return rows_markup(item["rows"], ctl)


def compose_markup():
    return ui.kb([ui.btn("⬅ Back", "cb", raw=False), ui.btn("📤 Send", "cs", raw=False, color=ui.GREEN)],
                 [ui.btn("🗑 Delete", "cd", raw=False, color=ui.RED), ui.btn("👁 Preview", "cv", raw=False, color=ui.BLUE)])


# ------------------------------------------------------------------------- menu
def _menu_kb():
    return ui.kb([ui.btn("📝 Create Post", "pc:0", raw=False, color=ui.GREEN), ui.btn("✏️ Edit Posts", "pe:0", raw=False, color=ui.BLUE)],
                 [ui.btn("⬅ Back", "home", raw=False)])


@cb("pm")
async def cb_menu(client, cq, args):
    await _cleanup(client, cq.from_user.id)
    await ui.edit(cq.message, INTRO, _menu_kb())


async def on_post_cmd(client, message) -> None:
    await _cleanup(client, message.from_user.id)
    await ui.send(client, message.chat.id, INTRO, _menu_kb())


@cb("pc")
async def cb_pick_channel(client, cq, args):
    chans = await prefs.all_channels()
    if not chans:
        await cq.answer("No channels yet - add me as admin to a channel first.", show_alert=True)
        return
    markup, _, _ = ui.channel_picker(chans, int(args[0]) if args else 0, "pcp", "pc", "pm")
    await ui.edit(cq.message, ui.bq(ui.sc("📝 create post - choose the channel:")), markup)


@cb("pcp")
async def cb_picked(client, cq, args):
    await _begin(client, cq.message, cq.from_user.id, int(args[0]))


@cb("pn")                      # "Create Post" inside a channel's own menu
async def cb_from_channel(client, cq, args):
    await _begin(client, cq.message, cq.from_user.id, int(args[0]))


async def _begin(client, message, uid: int, cid: int) -> None:
    await _cleanup(client, uid)
    ch = await prefs.get_channel(cid)
    if not ch:
        return
    state.set_(uid, "compose", cid=cid, chat=message.chat.id, items=[], prev=[], ctl=message.id)
    await ui.edit(message, ui.bq(f'{ui.sc("here it is: ")}"<b>{esc(ch["title"])}</b>"\n\n' +
                                 ui.sc("send me one or multiple messages you want to include in the post. "
                                       "it can be anything - a text, photo, video, even a sticker.")),
                  compose_markup())


async def _cleanup(client, uid: int) -> None:
    """drop an unfinished draft (the helper copies in the owner's chat) and any waiting state"""
    st = state.get(uid)
    if st.get("mode") == "compose":
        mids = [i["mid"] for i in st["items"]] + st["prev"] + ([st["prompt"]] if st.get("prompt") else [])
        if mids:
            try:
                await client.delete_messages(st["chat"], mids)
            except Exception:
                pass
    state.clear(uid)


# ------------------------------------------------------------------------- composing
@inp("compose")
async def in_compose(client, message, st):
    if st.get("await") == "btns":
        await _take_buttons(client, message, st)
        return
    item = {"mid": 0, "rows": [], "silent": False, "has_media": bool(message.media),
            "preview": (message.text or message.caption or f"[{(message.media.value if message.media else 'message')}]")[:40]}
    try:
        placeholder = await message.copy(message.chat.id, reply_markup=ui.kb([ui.btn("…", "noop")]))
    except Exception as e:
        await message.reply_text(ui.bq(ui.sc("❌ i can't use that kind of message: ") + esc(str(e)[:120])))
        return
    item["mid"] = placeholder.id
    st["items"].append(item)
    await client.edit_message_reply_markup(message.chat.id, item["mid"], item_markup(item))
    try:
        await message.delete()
    except Exception:
        pass


async def _item(st: dict, mid: int) -> dict | None:
    return next((i for i in st.get("items", []) if i["mid"] == mid), None)


@cb("ib")
async def cb_item(client, cq, args):
    uid = cq.from_user.id
    st = state.get(uid)
    act, mid = args[0], int(args[1])
    item = await _item(st, mid) if st.get("mode") == "compose" else None
    if item is None:
        await cq.answer("This draft expired - start again with /post.", show_alert=True)
        return
    chat = st["chat"]
    if act == "au":
        st["await"], st["target"] = "btns", mid
        prompt = await client.send_message(chat, ui.bq(esc(URL_HELP)), reply_markup=ui.kb([ui.btn("✖️ Cancel", "ibc", raw=False, color=ui.RED)]))
        st["prompt"] = prompt.id
    elif act == "du":
        item["rows"] = []
        await client.edit_message_reply_markup(chat, mid, item_markup(item))
    elif act == "sil":
        item["silent"] = not item["silent"]
        await client.edit_message_reply_markup(chat, mid, item_markup(item))
        await cq.answer("Silent: members get no notification sound" if item["silent"] else "Notify: ON", show_alert=False)
    elif act == "rm":
        st["items"].remove(item)
        await client.delete_messages(chat, mid)


@cb("ibc")
async def cb_btn_cancel(client, cq, args):
    st = state.get(cq.from_user.id)
    if st.get("mode") == "compose":
        st.pop("await", None)
        st.pop("target", None)
        st.pop("prompt", None)
    try:
        await cq.message.delete()
    except Exception:
        pass


async def _take_buttons(client, message, st) -> None:
    rows, errors = urlbuttons.parse(message.text or "")
    if errors or not rows:
        await message.reply_text(ui.bq(ui.sc("❌ ") + esc("; ".join(errors[:3]) or "no buttons found") + "\n" + ui.sc("send the list again, or cancel.")))
        return
    item = await _item(st, st["target"])
    if item is None:
        st.pop("await", None)
        return
    item["rows"] = rows
    await client.edit_message_reply_markup(st["chat"], item["mid"], item_markup(item))
    st.pop("await", None)
    st.pop("target", None)
    for mid in (st.pop("prompt", None), message.id):
        try:
            if mid:
                await client.delete_messages(st["chat"], mid)
        except Exception:
            pass
    note = await client.send_message(st["chat"], ui.bq(ui.sc("✅ url buttons saved. you can continue to send me messages, or press send.")))
    st["prev"].append(note.id)


@cb("cv")
async def cb_preview(client, cq, args):
    st = state.get(cq.from_user.id)
    if st.get("mode") != "compose" or not st["items"]:
        await cq.answer("Send me at least one message first.", show_alert=True)
        return
    chat = st["chat"]
    if st["prev"]:
        try:
            await client.delete_messages(chat, st["prev"])
        except Exception:
            pass
        st["prev"] = []
    for item in st["items"]:
        m = await client.copy_message(chat, chat, item["mid"], reply_markup=rows_markup(item["rows"]))
        st["prev"].append(m.id)
    note = await client.send_message(chat, ui.bq(ui.sc(f"👆 preview - {len(st['items'])} message(s), exactly as they will be posted.")),
                                     reply_markup=ui.kb([ui.btn("✖️ Close Preview", "cvx", raw=False)]))
    st["prev"].append(note.id)


@cb("cvx")
async def cb_preview_close(client, cq, args):
    st = state.get(cq.from_user.id)
    if st.get("mode") == "compose" and st["prev"]:
        try:
            await client.delete_messages(st["chat"], st["prev"])
        except Exception:
            pass
        st["prev"] = []


@cb("cd")
async def cb_delete(client, cq, args):
    await _cleanup(client, cq.from_user.id)
    await ui.edit(cq.message, INTRO, _menu_kb())


@cb("cb")
async def cb_back(client, cq, args):
    await _cleanup(client, cq.from_user.id)
    chans = await prefs.all_channels()
    markup, _, _ = ui.channel_picker(chans, 0, "pcp", "pc", "pm")
    await ui.edit(cq.message, ui.bq(ui.sc("📝 create post - choose the channel:")), markup)


def post_link(ch: dict, mid: int) -> str:
    if ch.get("username"):
        return f"https://t.me/{ch['username']}/{mid}"
    return f"https://t.me/c/{str(ch['id'])[4:]}/{mid}"


@cb("cs")
async def cb_send(client, cq, args):
    uid = cq.from_user.id
    st = state.get(uid)
    if st.get("mode") != "compose" or not st["items"]:
        await cq.answer("Send me at least one message first.", show_alert=True)
        return
    if st.get("sending"):
        return
    st["sending"] = True
    ch = await prefs.get_channel(st["cid"])
    chat, sent_ids = st["chat"], []
    await ui.edit(cq.message, ui.bq(ui.sc("📤 posting…")))
    try:
        for item in list(st["items"]):
            for attempt in range(2):
                try:
                    m = await client.copy_message(ch["id"], chat, item["mid"], reply_markup=rows_markup(item["rows"]),
                                                  disable_notification=item["silent"])
                    break
                except Exception as e:
                    if type(e).__name__ == "FloodWait" and attempt == 0:
                        await asyncio.sleep(flood_secs(e) + 1)
                        continue
                    raise
            sent_ids.append(m.id)
            await pipeline.record_post(ch["id"], m.id, "photo" if item["has_media"] else "text", item["preview"] or "post", "custom")
            st["items"].remove(item)
            try:
                await client.delete_messages(chat, item["mid"])
            except Exception:
                pass
    except Exception as e:
        log.exception("custom post failed")
        await ui.edit(cq.message, ui.bq(ui.sc(f"❌ sent {len(sent_ids)}, then telegram refused: ") + esc(str(e)[:200]) + "\n" +
                                        ui.sc("make sure i'm an admin there with post rights. the unsent messages are still in your draft.")),
                      compose_markup())
        st["sending"] = False
        return
    await _cleanup(client, uid)
    rows = [[ui.btn("🔗 Open Post", url=post_link(ch, sent_ids[0]), raw=False, color=ui.BLUE)],
            [ui.btn("📝 New Post Here", f"pcp:{ch['id']}", raw=False, color=ui.GREEN), ui.btn("🏠 Home", "home", raw=False)]]
    await ui.edit(cq.message, ui.bq(ui.sc(f"✅ posted {len(sent_ids)} message(s) to ") + f"<b>{esc(ch['title'])}</b>"), ui.kb(*rows))


# ------------------------------------------------------------------------- edit posts
@cb("pe")
async def cb_edit_pick(client, cq, args):
    chans = await prefs.all_channels()
    if not chans:
        await cq.answer("No channels yet.", show_alert=True)
        return
    markup, _, _ = ui.channel_picker(chans, int(args[0]) if args else 0, "pep", "pe", "pm")
    await ui.edit(cq.message, ui.bq(ui.sc("✏️ edit posts - choose the channel:")), markup)


@cb("pep")
async def cb_edit_list(client, cq, args):
    cid = int(args[0])
    state.clear(cq.from_user.id)
    posts = sorted([p for p in await db.all("posts") if p["chat"] == cid], key=lambda p: p["ts"], reverse=True)[:8]
    rows = [[ui.btn(f"{'🤖' if p['source'] == 'auto' else '✍️'} {p['preview']}"[:40], f"pev:{cid}:{p['mid']}")] for p in posts]
    rows.append([ui.btn("⬅ Back", "pe:0", raw=False)])
    text = ui.sc("✏️ latest posts i made here (🤖 auto, ✍️ custom):") if posts else ui.sc("nothing posted through me in this channel yet.")
    await ui.edit(cq.message, ui.bq(text), ui.kb(*rows))


@cb("pev")
async def cb_edit_post(client, cq, args):
    cid, mid = int(args[0]), int(args[1])
    state.clear(cq.from_user.id)
    p = await db.get("posts", f"{cid}:{mid}")
    if not p:
        await cq.answer("Post not found.", show_alert=True)
        return
    ch = await prefs.get_channel(cid) or {"id": cid, "username": ""}
    await ui.edit(cq.message, ui.bq(ui.sc("✏️ ") + f"<b>{esc(p['preview'])}</b>" +
                                    ("\n" + ui.sc("auto post: changing the buttons removes the download buttons.") if p["source"] == "auto" else "")),
                  ui.kb([ui.btn("✏️ Edit Text", f"pet:{cid}:{mid}", raw=False, color=ui.BLUE),
                         ui.btn("🔘 Edit Buttons", f"peb:{cid}:{mid}", raw=False, color=ui.BLUE)],
                        [ui.btn("🧹 Remove Buttons", f"per:{cid}:{mid}", raw=False), ui.btn("🗑 Delete Post", f"ped:{cid}:{mid}", raw=False, color=ui.RED)],
                        [ui.btn("🔗 Open", url=post_link(ch, mid), raw=False)],
                        [ui.btn("⬅ Back", f"pep:{cid}", raw=False)]))


@cb("pet")
async def cb_edit_text(client, cq, args):
    state.set_(cq.from_user.id, "edit_text", cid=int(args[0]), mid=int(args[1]))
    await ui.edit(cq.message, ui.bq(ui.sc("✏️ send the new text / caption. formatting is kept.")),
                  ui.kb([ui.btn("✖️ Cancel", f"pev:{args[0]}:{args[1]}", raw=False, color=ui.RED)]))


@inp("edit_text")
async def in_edit_text(client, message, st):
    src = message.text or message.caption
    if not src:
        await message.reply_text(ui.bq(ui.sc("😕 send text.")))
        return
    p = await db.get("posts", f"{st['cid']}:{st['mid']}")
    cur = (await client.get_messages(st["cid"], st["mid"])).reply_markup
    try:
        if p and p["kind"] == "photo":
            await client.edit_message_caption(st["cid"], st["mid"], src.html, parse_mode=enums.ParseMode.HTML, reply_markup=cur)
        else:
            await client.edit_message_text(st["cid"], st["mid"], src.html, parse_mode=enums.ParseMode.HTML, reply_markup=cur)
    except Exception as e:
        await message.reply_text(ui.bq(ui.sc("❌ telegram refused: ") + esc(str(e)[:150])))
        return
    state.clear(message.from_user.id)
    await message.reply_text(ui.bq(ui.sc("✅ updated.")), reply_markup=ui.kb([ui.btn("⬅ Back", f"pev:{st['cid']}:{st['mid']}", raw=False)]))


@cb("peb")
async def cb_edit_buttons(client, cq, args):
    state.set_(cq.from_user.id, "edit_btns", cid=int(args[0]), mid=int(args[1]))
    await ui.edit(cq.message, ui.bq(esc(URL_HELP)), ui.kb([ui.btn("✖️ Cancel", f"pev:{args[0]}:{args[1]}", raw=False, color=ui.RED)]))


@inp("edit_btns")
async def in_edit_buttons(client, message, st):
    rows, errors = urlbuttons.parse(message.text or "")
    if errors or not rows:
        await message.reply_text(ui.bq(ui.sc("❌ ") + esc("; ".join(errors[:3]) or "no buttons found")))
        return
    try:
        await client.edit_message_reply_markup(st["cid"], st["mid"], rows_markup(rows))
    except Exception as e:
        await message.reply_text(ui.bq(ui.sc("❌ telegram refused: ") + esc(str(e)[:150])))
        return
    state.clear(message.from_user.id)
    await message.reply_text(ui.bq(ui.sc("✅ buttons updated.")), reply_markup=ui.kb([ui.btn("⬅ Back", f"pev:{st['cid']}:{st['mid']}", raw=False)]))


@cb("per")
async def cb_remove_buttons(client, cq, args):
    await client.edit_message_reply_markup(int(args[0]), int(args[1]), None)
    await cq.answer("Buttons removed", show_alert=False)


@cb("ped")
async def cb_delete_ask(client, cq, args):
    await ui.edit(cq.message, ui.bq(ui.sc("🗑 delete this post from the channel? this can't be undone.")),
                  ui.kb([ui.btn("✅ Yes, delete", f"pedc:{args[0]}:{args[1]}", raw=False, color=ui.RED),
                         ui.btn("✖️ No", f"pev:{args[0]}:{args[1]}", raw=False)]))


@cb("pedc")
async def cb_delete_do(client, cq, args):
    cid, mid = int(args[0]), int(args[1])
    try:
        await client.delete_messages(cid, mid)
    except Exception as e:
        await cq.answer(f"Telegram refused: {str(e)[:100]}", show_alert=True)
        return
    await db.delete("posts", f"{cid}:{mid}")
    cq.data = f"pep:{cid}"
    await cb_edit_list(client, cq, [str(cid)])
