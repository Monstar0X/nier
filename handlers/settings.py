"""Global settings screen + force-subscribe channels."""
from __future__ import annotations

import prefs
import state
import ui
from helpers import esc, forwarded_chat, parse_chat_ref
from .router import cb, inp
import autodelete

CYCLES = {
    "delay": [0, 15, 30, 45, 60, 120, 300],
    "per_row": [1, 2, 3, 4],
    "btn_color": ["", "blue", "green", "red"],
    "thumb_style": ["wide", "banner", "poster"],
    "sticker_where": ["both", "channel", "main"],
    "del_timer": [300, 600, 1800, 3600],
}
BOOLS = {"auto_post", "main_post", "show_size", "protect", "auto_delete", "notify", "sequence", "batch", "same_thumb", "sticker_on"}
TEXTS = {  # key -> (label, hint)
    "community": ("Community name", "shown in every caption as bold text, e.g. OFFICIAL_SWORDSMITH"),
    "community_link": ("Community link", "makes the community name a link. send 'none' to remove it."),
    "main_btn": ("Main-post button text", "text of the button under the main-channel post, e.g. 📥 Download Now"),
}


STYLE_LABEL = {"wide": "16:9", "banner": "Banner", "poster": "Poster"}


def _color(v: str) -> str:
    return {"": "none", "blue": "🔵 blue", "green": "🟢 green", "red": "🔴 red"}[v]


async def settings_screen():
    s = await prefs.get()
    text = ui.bq(
        ui.sc("⚙️ settings\n\n") +
        ui.sc("◈ channels: ") + f"<b>{len(await prefs.all_channels())}</b>\n" +
        ui.sc("◈ community: ") + f"<b>{esc(s['community']) or '-'}</b>\n" +
        ui.sc("◈ wait for other qualities: ") + f"<b>{s['delay']}s</b>\n" +
        ui.sc("◈ force-sub channels: ") + f"<b>{len(s['fsub'])}</b>", expandable=True)
    markup = ui.kb(
        [ui.btn("⚡ Auto Post: " + ui.onoff(s["auto_post"]), "sg:auto_post", raw=False),
         ui.btn("📰 Main Post: " + ui.onoff(s["main_post"]), "sg:main_post", raw=False)],
        [ui.btn("🔢 Sequence: " + ui.onoff(s["sequence"]), "sg:sequence", raw=False),
         ui.btn("📚 Batch: " + ui.onoff(s["batch"]), "sg:batch", raw=False)],
        [ui.btn(f"⏱ Delay: {s['delay']}s", "sg:delay", raw=False), ui.btn(f"🔢 Buttons/Row: {s['per_row']}", "sg:per_row", raw=False)],
        [ui.btn("📦 File Size: " + ui.onoff(s["show_size"]), "sg:show_size", raw=False),
         ui.btn("🎨 Button Color: " + _color(s["btn_color"]), "sg:btn_color", raw=False)],
        [ui.btn("🖼 AniList Art: " + STYLE_LABEL[s["thumb_style"]], "sg:thumb_style", raw=False),
         ui.btn("🔁 Same Thumb: " + ui.onoff(s["same_thumb"]), "sg:same_thumb", raw=False)],
        [ui.btn("🖼 Default Thumb", "th:g:p", raw=False), ui.btn("🎬 Default Main Thumb", "th:g:m", raw=False)],
        [ui.btn("📝 Default Caption", "cp:g:p", raw=False), ui.btn("📰 Default Main Caption", "cp:g:m", raw=False)],
        [ui.btn("🏘 Community", "gt:community", raw=False), ui.btn("🔗 Community Link", "gt:community_link", raw=False)],
        [ui.btn("🔘 Main Button Text", "gt:main_btn", raw=False)],
        [ui.btn("🎴 Sticker: " + ui.onoff(s["sticker_on"]), "sg:sticker_on", raw=False),
         ui.btn("📍 Sticker In: " + s["sticker_where"].title(), "sg:sticker_where", raw=False)],
        [ui.btn("🎴 Set Sticker", "sk", raw=False, color=ui.BLUE)],
        [ui.btn("🛡 Protect Files: " + ui.onoff(s["protect"]), "sg:protect", raw=False),
         ui.btn("🗑 Auto Delete: " + ui.onoff(s["auto_delete"]), "sg:auto_delete", raw=False)],
        [ui.btn(f"⏳ Delete After: {autodelete.fmt(s['del_timer'])}", "sg:del_timer", raw=False),
         ui.btn("🔔 Owner Alerts: " + ui.onoff(s["notify"]), "sg:notify", raw=False)],
        [ui.btn("📣 Force Subscribe", "fs", raw=False, color=ui.BLUE)],
        [ui.btn("⬅ Back", "home", raw=False)],
    )
    return text, markup


@cb("st")
async def cb_settings(client, cq, args):
    state.clear(cq.from_user.id)
    text, markup = await settings_screen()
    await ui.edit(cq.message, text, markup)


async def on_settings_cmd(client, message) -> None:
    text, markup = await settings_screen()
    await ui.send(client, message.chat.id, text, markup)


@cb("sg")
async def cb_toggle(client, cq, args):
    key = args[0]
    s = await prefs.get()
    if key in BOOLS:
        await prefs.set_(**{key: not s[key]})
    elif key in CYCLES:
        opts = CYCLES[key]
        i = opts.index(s[key]) if s[key] in opts else -1
        await prefs.set_(**{key: opts[(i + 1) % len(opts)]})
    text, markup = await settings_screen()
    await ui.edit(cq.message, text, markup)


@cb("gt")
async def cb_text(client, cq, args):
    key = args[0]
    label, hint = TEXTS[key]
    s = await prefs.get()
    state.set_(cq.from_user.id, "gtext", key=key)
    await ui.edit(cq.message, ui.bq(f"<b>{esc(label)}</b>\n" + ui.sc("current: ") + (esc(s[key]) or ui.sc("not set")) + "\n\n" +
                                    ui.sc(hint) + "\n\n" + ui.sc("send the new value:")),
                  ui.kb([ui.btn("⬅ Back", "st", raw=False, color=ui.RED)]))


@inp("gtext")
async def in_text(client, message, st):
    text = (message.text or "").strip()
    if not text:
        await message.reply_text(ui.bq(ui.sc("😕 send text.")))
        return
    if st["key"] == "community_link":
        if text.lower() in ("none", "-", "off"):
            text = ""
        elif not text.startswith(("http://", "https://")):
            await message.reply_text(ui.bq(ui.sc("😕 that doesn't look like a link (start with https://).")))
            return
    await prefs.set_(**{st["key"]: text})
    state.clear(message.from_user.id)
    await message.reply_text(ui.bq(ui.sc("✅ saved.")), reply_markup=ui.kb([ui.btn("⚙️ Settings", "st", raw=False)]))


# ---------------------------------------------------------------- sticker
@cb("sk")
async def cb_sticker(client, cq, args):
    state.set_(cq.from_user.id, "sticker")
    await ui.edit(cq.message, ui.bq(ui.sc("🎴 send me the sticker that should follow every new post.")),
                  ui.kb([ui.btn("⬅ Back", "st", raw=False, color=ui.RED)]))


@inp("sticker")
async def in_sticker(client, message, st):
    if not message.sticker:
        await message.reply_text(ui.bq(ui.sc("😕 send a sticker (not a photo or text).")))
        return
    await prefs.set_(sticker=message.sticker.file_id, sticker_on=True)
    state.clear(message.from_user.id)
    await message.reply_sticker(message.sticker.file_id)
    await message.reply_text(ui.bq(ui.sc("✅ sticker saved and turned on.")), reply_markup=ui.kb([ui.btn("⚙️ Settings", "st", raw=False)]))


# ---------------------------------------------------------------- force subscribe
async def _fs_screen():
    s = await prefs.get()
    lines = "\n".join(f"• <b>{esc(c['title'])}</b> <code>{c['id']}</code>" for c in s["fsub"]) or ui.sc("none yet")
    text = ui.bq(ui.sc("📣 force subscribe\nusers must join these channels before they get a file.\n\n") + lines)
    return text, ui.kb([ui.btn("➕ Add", "fsa", raw=False, color=ui.GREEN), ui.btn("➖ Remove", "fsr", raw=False, color=ui.RED)],
                       [ui.btn("⬅ Back", "st", raw=False)])


@cb("fs")
async def cb_fs(client, cq, args):
    state.clear(cq.from_user.id)
    text, markup = await _fs_screen()
    await ui.edit(cq.message, text, markup)


@cb("fsa")
async def cb_fs_add(client, cq, args):
    state.set_(cq.from_user.id, "fsadd")
    await ui.edit(cq.message, ui.bq(ui.sc("➕ add me to that channel as admin, then send its id / @username or forward a post from it.")),
                  ui.kb([ui.btn("⬅ Back", "fs", raw=False, color=ui.RED)]))


@inp("fsadd")
async def in_fs_add(client, message, st):
    fc = forwarded_chat(message)
    ref = fc.id if fc is not None else parse_chat_ref(message.text or "")
    if ref is None:
        await message.reply_text(ui.bq(ui.sc("😕 send the channel id, @username or forward a post.")))
        return
    try:
        chat = await client.get_chat(ref)
        await client.get_chat_member(chat.id, "me")
    except Exception:
        await message.reply_text(ui.bq(ui.sc("❌ i can't see that channel - add me as admin first.")))
        return
    s = await prefs.get()
    if not any(c["id"] == chat.id for c in s["fsub"]):
        s["fsub"].append({"id": chat.id, "title": chat.title or str(chat.id), "link": ""})
        await prefs.set_(fsub=s["fsub"])
    state.clear(message.from_user.id)
    await message.reply_text(ui.bq(ui.sc("✅ added ") + f"<b>{esc(chat.title)}</b>"), reply_markup=ui.kb([ui.btn("📣 Force Subscribe", "fs", raw=False)]))


@cb("fsr")
async def cb_fs_remove(client, cq, args):
    s = await prefs.get()
    if not s["fsub"]:
        await cq.answer("Nothing to remove.", show_alert=True)
        return
    rows = [[ui.btn(c["title"][:30], f"fsx:{c['id']}", color=ui.RED)] for c in s["fsub"]]
    rows.append([ui.btn("⬅ Back", "fs", raw=False)])
    await ui.edit(cq.message, ui.bq(ui.sc("➖ which one?")), ui.kb(*rows))


@cb("fsx")
async def cb_fs_remove_do(client, cq, args):
    s = await prefs.get()
    await prefs.set_(fsub=[c for c in s["fsub"] if str(c["id"]) != args[0]])
    text, markup = await _fs_screen()
    await ui.edit(cq.message, text, markup)
