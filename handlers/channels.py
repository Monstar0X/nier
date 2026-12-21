"""Channels: add / remove / list, the per-channel settings (thumbnail, caption, title, genres, ...), auto-registration."""
from __future__ import annotations

import html
import logging

from pyrogram import enums

import config
import pipeline
import prefs
import state
import ui
from helpers import ctx, esc, forwarded_chat, parse_chat_ref
from store import db
from .router import cb, inp

log = logging.getLogger("channels")
FIELDS = {  # key -> (channel field, label, is_list)
    "title": ("title_override", "Title", False),
    "genres": ("genres_override", "Genres", True),
    "link": ("link", "Channel link (main-post button)", False),
    "aliases": ("aliases", "Aliases (other names used in file names)", True),
}


def _back_home():
    return ui.kb([ui.btn("🏠 Home", "home", raw=False)])


def _chan_menu_kb():
    return ui.kb(
        [ui.btn("➕ Add Channel", "cha", raw=False, color=ui.GREEN), ui.btn("➖ Remove Channel", "chr", raw=False, color=ui.RED)],
        [ui.btn("📜 Channels List", "chl:0", raw=False, color=ui.BLUE)],
        [ui.btn("🔄 Sync Names", "chs", raw=False), ui.btn("⬅ Back", "home", raw=False)],
    )


CHM_TEXT = ui.bq(ui.sc("📢 channels\n\nadd me as admin to an anime channel and it appears here by itself. "
                       "open a channel to set its thumbnail, caption and more, or to create a custom post."))


@cb("chm")
async def cb_chm(client, cq, args):
    state.clear(cq.from_user.id)
    await ui.edit(cq.message, CHM_TEXT, _chan_menu_kb())


async def on_channels_cmd(client, message) -> None:
    await ui.send(client, message.chat.id, CHM_TEXT, _chan_menu_kb())


# ------------------------------------------------------------------------------ register / verify
def _rights_note(member) -> str:
    p = getattr(member, "privileges", None)
    if p is None:
        return ""
    lacking = [n for n, ok in (("post messages", getattr(p, "can_post_messages", True)),
                               ("edit messages", getattr(p, "can_edit_messages", True))) if not ok]
    return ui.sc("⚠️ i'm missing the right to: ") + ", ".join(lacking) if lacking else ""


async def register_channel(client, chat, member=None) -> tuple[dict, bool]:
    ch = await prefs.get_channel(chat.id)
    created = ch is None
    if created:
        ch = prefs.new_channel(chat.id, chat.title or str(chat.id), chat.username or "")
    else:
        ch["title"], ch["username"] = chat.title or ch["title"], chat.username or ""
    await prefs.save_channel(ch)
    return ch, created


async def verify_and_add(client, ref) -> tuple[str, str]:
    """-> (text, kind)  kind: ok | err"""
    try:
        chat = await client.get_chat(ref)
    except Exception:
        return ui.sc("❌ i can't find that channel. add me as admin first, then send its id, @username or forward a post."), "err"
    if chat.type != enums.ChatType.CHANNEL:
        return ui.sc("❌ that is not a channel."), "err"
    if chat.id in (config.DB_CHANNEL, config.MAIN_CHANNEL):
        return ui.sc("❌ that is the database / main channel - it can't be an anime channel."), "err"
    try:
        member = await client.get_chat_member(chat.id, "me")
    except Exception:
        return ui.sc("❌ i'm not in that channel. add me as an admin first."), "err"
    if member.status != enums.ChatMemberStatus.ADMINISTRATOR:
        return ui.sc("❌ i must be an admin there (with post + edit rights)."), "err"
    ch, created = await register_channel(client, chat, member)
    note = _rights_note(member)
    return (ui.sc("✅ channel " + ("added" if created else "updated") + "\n") + f"<b>{esc(ch['title'])}</b>" +
            (f"\n{note}" if note else "")), "ok"


async def on_my_member(client, upd) -> None:
    """the bot itself was added to / promoted in / removed from a channel"""
    chat = upd.chat
    if chat is None or chat.type != enums.ChatType.CHANNEL:
        return
    new = upd.new_chat_member
    if new is not None and (new.user is None or new.user.id != ctx.bot_id):
        return
    status = new.status if new is not None else None
    if status == enums.ChatMemberStatus.ADMINISTRATOR:
        if chat.id in (config.DB_CHANNEL, config.MAIN_CHANNEL):
            return
        who = upd.from_user.id if upd.from_user else None
        if not config.is_owner(who):
            log.info("ignored: %s promoted me in %s", who, chat.title)
            return
        ch, created = await register_channel(client, chat, new)
        note = _rights_note(new)
        await pipeline.notify(client, ui.bq(ui.sc("✅ channel " + ("added" if created else "updated") + "\n") +
                                            f"<b>{esc(ch['title'])}</b>" + (f"\n{note}" if note else "")),
                              ui.kb([ui.btn("⚙️ Open", f"chv:{ch['id']}", raw=False, color=ui.BLUE)]))
    elif status in (None, enums.ChatMemberStatus.LEFT, enums.ChatMemberStatus.BANNED, enums.ChatMemberStatus.MEMBER):
        if await prefs.get_channel(chat.id):
            await prefs.remove_channel(chat.id)
            await pipeline.notify(client, ui.bq(ui.sc("➖ i lost my admin rights, so i removed ") + f"<b>{esc(chat.title)}</b>"))


# ------------------------------------------------------------------------------ add / remove / list
@cb("cha")
async def cb_add(client, cq, args):
    state.set_(cq.from_user.id, "addchan")
    await ui.edit(cq.message, ui.bq(ui.sc(
        "➕ add channel\n\n1. add me to the channel as admin (post + edit messages)\n"
        "   - i usually add it by myself at that moment.\n"
        "2. if it isn't in the list, send me its id, @username or forward a post from it.")),
        ui.kb([ui.btn("⬅ Back", "chm", raw=False, color=ui.RED)]))


@inp("addchan")
async def in_add(client, message, st):
    fc = forwarded_chat(message)
    ref = fc.id if fc is not None else parse_chat_ref(message.text or "")
    if ref is None:
        await message.reply_text(ui.bq(ui.sc("😕 send the channel id, @username, link, or forward a post from it.")))
        return
    text, kind = await verify_and_add(client, ref)
    if kind == "ok":
        state.clear(message.from_user.id)
    await message.reply_text(ui.bq(text), reply_markup=ui.kb([ui.btn("📜 Channels List", "chl:0", raw=False, color=ui.BLUE)]))


@cb("chs")
async def cb_sync(client, cq, args):
    n = 0
    for ch in await prefs.all_channels():
        before = ch["title"]
        ch = await pipeline.refresh_info(client, ch)
        n += before != ch["title"]
    await cq.answer(f"Synced - {n} name(s) changed", show_alert=False)


@cb("chr")
async def cb_remove_pick(client, cq, args):
    chans = await prefs.all_channels()
    if not chans:
        await cq.answer("No channels yet.", show_alert=True)
        return
    page = int(args[0]) if args and args[0].isdigit() else 0
    markup, _, _ = ui.channel_picker(chans, page, "chrq", "chr", "chm")
    await ui.edit(cq.message, ui.bq(ui.sc("➖ which channel should i remove?")), markup)


@cb("chrq")
async def cb_remove_confirm(client, cq, args):
    ch = await prefs.get_channel(int(args[0]))
    if not ch:
        return
    await ui.edit(cq.message, ui.bq(ui.sc("➖ remove ") + f"<b>{esc(ch['title'])}</b>?\n" +
                                    ui.sc("its settings are deleted. old posts stay in the channel.")),
                  ui.kb([ui.btn("✅ Yes, remove", f"chrc:{ch['id']}", raw=False, color=ui.RED),
                         ui.btn("✖️ No", f"chv:{ch['id']}", raw=False)]))


@cb("chrc")
async def cb_remove_do(client, cq, args):
    await prefs.remove_channel(int(args[0]))
    await ui.edit(cq.message, ui.bq(ui.sc("✅ removed.")), _chan_menu_kb())


@cb("chl")
async def cb_list(client, cq, args):
    chans = await prefs.all_channels()
    if not chans:
        await ui.edit(cq.message, ui.bq(ui.sc("📜 no channels yet - add me as admin to one.")), _chan_menu_kb())
        return
    markup, page, pages = ui.channel_picker(chans, int(args[0]) if args else 0, "chv", "chl", "chm")
    await ui.edit(cq.message, ui.bq(ui.sc(f"📜 channels list ({len(chans)})\nopen one to change its settings.")), markup)


# ------------------------------------------------------------------------------ one channel
def _src(ch: dict, key: str, meta_key: str) -> str:
    if ch[key]:
        return "custom ✅"
    return "anilist art" if (ch.get("meta") or {}).get(meta_key) else "global default"


async def channel_screen(cid: int):
    ch = await prefs.get_channel(cid)
    if not ch:
        return ui.bq(ui.sc("channel not found.")), ui.kb([ui.btn("⬅ Back", "chl:0", raw=False)])
    g = ", ".join(ch["genres_override"] or (ch.get("meta") or {}).get("genres") or []) or "-"
    text = ui.bq(
        f"<b>{esc(ch['title'])}</b>\n" + ui.sc("id: ") + f"<code>{ch['id']}</code>\n" +
        ui.sc("thumbnail: ") + _src(ch, "thumb", "cover") + "\n" +
        ui.sc("main thumbnail: ") + _src(ch, "main_thumb", "banner") + "\n" +
        ui.sc("caption: ") + ("custom ✅" if ch["caption"] else "default") + "\n" +
        ui.sc("genres: ") + esc(g) + "\n" +
        ui.sc("auto post: ") + ui.onoff(ch["auto"]) + ui.sc("  main post: ") + ui.onoff(ch["main_post"]) + "\n" +
        ui.sc("batch (one post per season): ") + ui.onoff(ch["batch"]) + "\n" +
        ui.sc("same thumb for both posts: ") + ui.onoff(ch["same_thumb"]) + "\n" +
        ui.sc("batch (one post per season): ") + ui.onoff(ch["batch"]))
    c = ch["id"]
    markup = ui.kb(
        [ui.btn("🖼 Thumbnail", f"th:{c}:p", raw=False, color=ui.BLUE), ui.btn("📝 Caption", f"cp:{c}:p", raw=False, color=ui.BLUE)],
        [ui.btn("📮 Create Post", f"pn:{c}", raw=False, color=ui.GREEN)],
        [ui.btn("🎬 Main Thumbnail", f"th:{c}:m", raw=False), ui.btn("📰 Main Caption", f"cp:{c}:m", raw=False)],
        [ui.btn("🏷 Title", f"fe:{c}:title", raw=False), ui.btn("🧬 Genres", f"fe:{c}:genres", raw=False)],
        [ui.btn("🔗 Link", f"fe:{c}:link", raw=False), ui.btn("🔤 Aliases", f"fe:{c}:aliases", raw=False)],
        [ui.btn("⚡ Auto: " + ui.onoff(ch["auto"]), f"tg:{c}:auto", raw=False),
         ui.btn("📰 Main: " + ui.onoff(ch["main_post"]), f"tg:{c}:main", raw=False)],
        [ui.btn("📚 Batch: " + ui.onoff(ch["batch"]), f"tg:{c}:batch", raw=False),
         ui.btn("🔁 Same Thumb: " + ui.onoff(ch["same_thumb"]), f"tg:{c}:same", raw=False)],
        [ui.btn("🔄 Refresh Info", f"rf:{c}", raw=False), ui.btn("🗑 Remove", f"chrq:{c}", raw=False, color=ui.RED)],
        [ui.btn("⬅ Back", "chl:0", raw=False)],
    )
    return text, markup


@cb("chv")
async def cb_channel(client, cq, args):
    state.clear(cq.from_user.id)
    text, markup = await channel_screen(int(args[0]))
    await ui.edit(cq.message, text, markup)


@cb("tg")
async def cb_toggle(client, cq, args):
    cid, which = int(args[0]), args[1]
    ch = await prefs.get_channel(cid)
    key = {"auto": "auto", "main": "main_post", "same": "same_thumb", "batch": "batch"}[which]
    await prefs.update_channel(cid, **{key: not ch[key]})
    text, markup = await channel_screen(cid)
    await ui.edit(cq.message, text, markup)


@cb("rf")
async def cb_refresh(client, cq, args):
    cid = int(args[0])
    ch = await prefs.get_channel(cid)
    ch = await pipeline.refresh_info(client, ch)
    ch["meta_ts"] = 0                      # force a new AniList lookup
    ch = await pipeline.ensure_meta(ch)
    await cq.answer("Refreshed" + ("" if ch["meta"] else " (no AniList match - set genres by hand)"), show_alert=not ch["meta"])
    text, markup = await channel_screen(cid)
    await ui.edit(cq.message, text, markup)


# ------------------------------------------------------------------------------ generic scope (global "g" or a channel id)
async def _scope(scope: str) -> dict | None:
    return await prefs.get() if scope == "g" else await prefs.get_channel(int(scope))


async def _scope_set(scope: str, **kw) -> None:
    if scope == "g":
        await prefs.set_(**kw)
    else:
        await prefs.update_channel(int(scope), **kw)


def _back(scope: str) -> str:
    return "st" if scope == "g" else f"chv:{scope}"


def _keys(kind: str) -> tuple[str, str]:
    return ("thumb", "caption") if kind == "p" else ("main_thumb", "main_caption")


# ---- thumbnails
@cb("th")
async def cb_thumb(client, cq, args):
    scope, kind = args[0], args[1]
    state.clear(cq.from_user.id)
    obj = await _scope(scope)
    tkey, _ = _keys(kind)
    what = "main-channel post" if kind == "m" else "channel post"
    cur = "custom ✅" if obj[tkey] else ("anilist art (automatic)" if scope != "g" else "none")
    await ui.edit(cq.message, ui.bq(ui.sc(f"🖼 thumbnail for the {what}\n\ncurrent: {cur}\n\n"
                                          "order: custom → anilist artwork → global default.")),
                  ui.kb([ui.btn("📤 Set Thumbnail", f"ths:{scope}:{kind}", raw=False, color=ui.GREEN),
                         ui.btn("👁 View", f"thv:{scope}:{kind}", raw=False)],
                        [ui.btn("🗑 Remove Custom", f"thr:{scope}:{kind}", raw=False, color=ui.RED)],
                        [ui.btn("⬅ Back", _back(scope), raw=False)]))


@cb("ths")
async def cb_thumb_set(client, cq, args):
    state.set_(cq.from_user.id, "thumb", scope=args[0], kind=args[1])
    await ui.edit(cq.message, ui.bq(ui.sc("📤 send me the new thumbnail as a photo (not as a file), or a direct image link.")),
                  ui.kb([ui.btn("⬅ Back", f"th:{args[0]}:{args[1]}", raw=False, color=ui.RED)]))


@inp("thumb")
async def in_thumb(client, message, st):
    ref = ""
    if message.photo:
        ref = message.photo.file_id
    elif message.text and message.text.strip().startswith("http"):
        ref = message.text.strip().split()[0]
    if not ref:
        await message.reply_text(ui.bq(ui.sc("😕 send a photo (compressed) or an image link.")))
        return
    tkey, _ = _keys(st["kind"])
    await _scope_set(st["scope"], **{tkey: ref})
    state.clear(message.from_user.id)
    await message.reply_text(ui.bq(ui.sc("✅ thumbnail saved.")),
                             reply_markup=ui.kb([ui.btn("⬅ Back", f"th:{st['scope']}:{st['kind']}", raw=False)]))


@cb("thr")
async def cb_thumb_remove(client, cq, args):
    tkey, _ = _keys(args[1])
    await _scope_set(args[0], **{tkey: ""})
    await cq.answer("Removed", show_alert=False)
    await cb_thumb(client, cq, args)


@cb("thv")
async def cb_thumb_view(client, cq, args):
    obj = await _scope(args[0])
    tkey, _ = _keys(args[1])
    ref = obj[tkey]
    if not ref and args[0] != "g":
        meta = obj.get("meta") or {}
        ref = meta.get("banner" if args[1] == "m" else "cover") or meta.get("cover") or ""
    if not ref:
        await cq.answer("No thumbnail set yet.", show_alert=True)
        return
    await client.send_photo(cq.message.chat.id, ref, reply_markup=ui.kb([ui.btn("✖️ Close", "del", raw=False)]))


# ---- captions
PLACEHOLDER_HELP = ("{title} {season} {episode} {audio} {genres} {community} {channel}\n"
                    "(a line whose placeholder is empty is skipped - e.g. no genres, no genres line)")


@cb("cp")
async def cb_caption(client, cq, args):
    scope, kind = args[0], args[1]
    state.clear(cq.from_user.id)
    from captions import DEFAULT_MAIN, DEFAULT_POST
    obj = await _scope(scope)
    _, ckey = _keys(kind)
    default = DEFAULT_MAIN if kind == "m" else DEFAULT_POST
    cur = obj[ckey] or default
    label = ("custom ✅" if obj[ckey] else "default")
    await ui.edit(cq.message, ui.bq(ui.sc(f"📝 caption ({'main post' if kind == 'm' else 'channel post'}) - {label}\n\n") +
                                    f"<code>{html.escape(cur)[:600]}</code>"),
                  ui.kb([ui.btn("✏️ Set Caption", f"cps:{scope}:{kind}", raw=False, color=ui.GREEN),
                         ui.btn("👁 Preview", f"cpv:{scope}:{kind}", raw=False)],
                        [ui.btn("♻️ Reset To Default", f"cpr:{scope}:{kind}", raw=False, color=ui.RED)],
                        [ui.btn("⬅ Back", _back(scope), raw=False)]))


@cb("cps")
async def cb_caption_set(client, cq, args):
    state.set_(cq.from_user.id, "caption", scope=args[0], kind=args[1])
    await ui.edit(cq.message, ui.bq(ui.sc("✏️ send the new caption. bold / italic / links / quotes keep their formatting.\n\nplaceholders:\n") +
                                    f"<code>{html.escape(PLACEHOLDER_HELP)}</code>"),
                  ui.kb([ui.btn("⬅ Back", f"cp:{args[0]}:{args[1]}", raw=False, color=ui.RED)]))


async def _preview_caption(scope: str, kind: str, template: str) -> str:
    import captions
    s = await prefs.get()
    cx = dict(captions.SAMPLE)
    cx["community"] = captions.community_html(s["community"], s["community_link"])
    return captions.render(template, cx)


@inp("caption")
async def in_caption(client, message, st):
    src = message.text or message.caption
    if not src:
        await message.reply_text(ui.bq(ui.sc("😕 send the caption as text.")))
        return
    template = (message.text or message.caption).html
    try:
        preview = await _preview_caption(st["scope"], st["kind"], template)
        sent = await message.reply_text(preview)
    except Exception as e:
        await message.reply_text(ui.bq(ui.sc("❌ telegram rejected that caption: ") + esc(str(e)[:150]) + "\n" + ui.sc("send it again.")))
        return
    _, ckey = _keys(st["kind"])
    await _scope_set(st["scope"], **{ckey: template})
    state.clear(message.from_user.id)
    await sent.reply_text(ui.bq(ui.sc("✅ caption saved - that is how it looks with sample data.")),
                          reply_markup=ui.kb([ui.btn("⬅ Back", f"cp:{st['scope']}:{st['kind']}", raw=False)]))


@cb("cpr")
async def cb_caption_reset(client, cq, args):
    _, ckey = _keys(args[1])
    await _scope_set(args[0], **{ckey: ""})
    await cq.answer("Reset to default", show_alert=False)
    await cb_caption(client, cq, args)


@cb("cpv")
async def cb_caption_preview(client, cq, args):
    from captions import DEFAULT_MAIN, DEFAULT_POST
    obj = await _scope(args[0])
    _, ckey = _keys(args[1])
    template = obj[ckey] or (DEFAULT_MAIN if args[1] == "m" else DEFAULT_POST)
    await client.send_message(cq.message.chat.id, await _preview_caption(args[0], args[1], template),
                              reply_markup=ui.kb([ui.btn("✖️ Close", "del", raw=False)]))


# ---- text fields (title, genres, link, aliases)
@cb("fe")
async def cb_field(client, cq, args):
    cid, f = int(args[0]), args[1]
    state.clear(cq.from_user.id)
    key, label, is_list = FIELDS[f]
    ch = await prefs.get_channel(cid)
    val = ch[key]
    shown = ", ".join(val) if is_list else val
    hint = {"title": "shown as the post title. empty = the channel's name.",
            "genres": "comma separated, e.g. Action, Fantasy. empty = from AniList.",
            "link": "button link of the main-channel post. empty = the channel's own link.",
            "aliases": "other names that appear in file names for this channel, comma separated."}[f]
    await ui.edit(cq.message, ui.bq(f"<b>{esc(label)}</b>\n" + ui.sc("current: ") + (esc(shown) or ui.sc("not set")) + "\n\n" + ui.sc(hint)),
                  ui.kb([ui.btn("✏️ Set", f"fes:{cid}:{f}", raw=False, color=ui.GREEN),
                         ui.btn("♻️ Clear", f"fer:{cid}:{f}", raw=False, color=ui.RED)],
                        [ui.btn("⬅ Back", f"chv:{cid}", raw=False)]))


@cb("fes")
async def cb_field_set(client, cq, args):
    state.set_(cq.from_user.id, "field", cid=int(args[0]), field=args[1])
    await ui.edit(cq.message, ui.bq(ui.sc("✏️ send the new value.")),
                  ui.kb([ui.btn("⬅ Back", f"fe:{args[0]}:{args[1]}", raw=False, color=ui.RED)]))


@inp("field")
async def in_field(client, message, st):
    key, label, is_list = FIELDS[st["field"]]
    text = (message.text or "").strip()
    if not text:
        await message.reply_text(ui.bq(ui.sc("😕 send text.")))
        return
    if st["field"] == "link" and not text.startswith(("http://", "https://", "t.me/")):
        await message.reply_text(ui.bq(ui.sc("😕 that doesn't look like a link.")))
        return
    value = [x.strip() for x in text.split(",") if x.strip()] if is_list else text
    if st["field"] == "link" and text.startswith("t.me/"):
        value = "https://" + text
    await prefs.update_channel(st["cid"], **{key: value})
    state.clear(message.from_user.id)
    await message.reply_text(ui.bq(ui.sc("✅ saved.")), reply_markup=ui.kb([ui.btn("⬅ Back", f"fe:{st['cid']}:{st['field']}", raw=False)]))


@cb("fer")
async def cb_field_clear(client, cq, args):
    key, _, is_list = FIELDS[args[1]]
    await prefs.update_channel(int(args[0]), **{key: [] if is_list else ""})
    await cq.answer("Cleared", show_alert=False)
    await cb_field(client, cq, args)


# ---- unmatched uploads
@cb("um")
async def cb_unmatched_pick(client, cq, args):
    msg = await pipeline.assign_pending(client, int(args[0]), int(args[1]))
    await ui.edit(cq.message, ui.bq("✅ " + esc(msg)))


@cb("ump")
async def cb_unmatched_page(client, cq, args):
    chans = await prefs.all_channels()
    markup, _, _ = ui.channel_picker(chans, int(args[1]), f"um:{args[0]}", f"ump:{args[0]}", f"umx:{args[0]}", back_label="🚫 Ignore")
    await cq.message.edit_reply_markup(markup)


@cb("umx")
async def cb_unmatched_ignore(client, cq, args):
    await db.delete("pending", int(args[0]))
    await ui.edit(cq.message, ui.bq(ui.sc("🚫 ignored.")))
