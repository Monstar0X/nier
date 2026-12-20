"""Look & feel: small-caps text, coloured buttons, screens that edit in place, 2-column channel picker."""
from __future__ import annotations

import inspect
import random
import re

from pyrogram.errors import MessageNotModified
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import config

try:
    from pyrogram.enums import ButtonStyle
except Exception:  # older build without coloured buttons
    ButtonStyle = None

_STYLE_OK = ButtonStyle is not None and "style" in inspect.signature(InlineKeyboardButton.__init__).parameters
STYLE_NAMES = {"blue": "PRIMARY", "primary": "PRIMARY", "green": "SUCCESS", "success": "SUCCESS",
               "red": "DANGER", "danger": "DANGER"}
BLUE, GREEN, RED = "blue", "green", "red"

_SC = str.maketrans("abcdefghijklmnopqrstuvwxyz", "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ")
_TAGS = re.compile(r"(<[^>]+>|&[a-zA-Z0-9#]+;)")


def sc(text: str) -> str:
    """'Hello <b>World</b>' -> 'ʜᴇʟʟᴏ <b>ᴡᴏʀʟᴅ</b>'  (tags and &entities are left alone)"""
    return "".join(p if i % 2 else p.lower().translate(_SC) for i, p in enumerate(_TAGS.split(text)))


def bq(text: str, expandable: bool = False) -> str:
    return f"<blockquote{' expandable' if expandable else ''}>{text}</blockquote>"


def btn(text: str, data: str | None = None, *, url: str | None = None, color: str | None = None,
        raw: bool = True) -> InlineKeyboardButton:
    """raw=True keeps the label exactly as given; raw=False turns it into small caps"""
    label = text if raw else sc(text)
    kw = {}
    name = STYLE_NAMES.get((color or "").lower())
    if name and _STYLE_OK:
        kw["style"] = getattr(ButtonStyle, name)
    if url:
        return InlineKeyboardButton(label, url=url, **kw)
    return InlineKeyboardButton(label, callback_data=data, **kw)


def kb(*rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([list(r) for r in rows if r])


def onoff(v: bool) -> str:
    return "ON ✅" if v else "OFF ❌"


# ---------------------------------------------------------------- screens
async def edit(message, text: str, markup=None) -> None:
    """edit a bot screen in place (photo screens carry their text as caption)"""
    try:
        if message.photo or message.video or message.animation or message.document:
            await message.edit_caption(text[:1024], reply_markup=markup)
        else:
            await message.edit_text(text, reply_markup=markup)
    except MessageNotModified:
        pass


async def send(client, chat_id: int, text: str, markup=None, pic: bool = True):
    if pic and config.PICS:
        try:
            return await client.send_photo(chat_id, random.choice(config.PICS), caption=text[:1024], reply_markup=markup)
        except Exception:
            pass
    return await client.send_message(chat_id, text, reply_markup=markup)


def channel_picker(chans: list[dict], page: int, pick: str, pager: str, back: str, per_page: int = 8,
                   back_label: str = "⬅ Back"):
    """2 buttons per line, `per_page` channels per page, ◀ Prev / Next ▶ and Back.
    callbacks:  {pick}:{channel_id}   {pager}:{page}   {back}"""
    pages = max(1, -(-len(chans) // per_page))
    page = max(0, min(page, pages - 1))
    chunk = chans[page * per_page:(page + 1) * per_page]
    rows, row = [], []
    for c in chunk:
        row.append(btn(f"{c.get('title') or c['id']}"[:28], f"{pick}:{c['id']}", color=BLUE))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    nav = []
    if page > 0:
        nav.append(btn("◀ Prev", f"{pager}:{page - 1}", raw=False))
    if pages > 1:
        nav.append(btn(f"{page + 1}/{pages}", "noop"))
    if page < pages - 1:
        nav.append(btn("Next ▶", f"{pager}:{page + 1}", raw=False))
    if nav:
        rows.append(nav)
    rows.append([btn(back_label, back, raw=False)])
    return kb(*rows), page, pages
