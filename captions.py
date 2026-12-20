"""Caption templates. Placeholders: {title} {season} {episode} {audio} {genres} {community} {channel} {quality}
Lines whose placeholder is empty are dropped (e.g. no genres known -> no Genres line)."""
from __future__ import annotations

import html
import re

DEFAULT_POST = (
    "<b>⧉ {title}</b>\n"
    "──────────────────────────\n"
    "‣  Sᴇᴀsᴏɴ: {season}\n"
    "‣  Eᴘɪsᴏᴅᴇs: {episode}\n"
    "‣  Aᴜᴅɪᴏ: {audio}\n"
    "‣  Gᴇɴʀᴇs: {genres}\n"
    "━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    "𝗖𝗢𝗠𝗠𝗨𝗡𝗜𝗧𝗬: {community}"
)
DEFAULT_MAIN = (
    "<b>➥ {title}</b>\n"
    "─────────────────────────\n"
    "‣  Sᴇᴀsᴏɴ: {season}\n"
    "‣  Eᴘɪsᴏᴅᴇs: {episode}\n"
    "‣  Aᴜᴅɪᴏ: {audio} || Multi Quality\n"
    "‣  Gᴇɴʀᴇs: {genres}\n"
    "━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    "𝗖𝗢𝗠𝗠𝗨𝗡𝗜𝗧𝗬: {community}"
)
PLACEHOLDERS = ("title", "season", "episode", "audio", "genres", "community", "channel", "quality")
SAMPLE = {"title": "Overgeared", "season": "01", "episode": "12", "audio": "Dual Audio",
          "genres": "Action, Adventure, Fantasy", "community": "OFFICIAL_SWORDSMITH",
          "channel": "Overgeared", "quality": "1080p"}

_TOKEN = re.compile(r"\{(" + "|".join(PLACEHOLDERS) + r")\}")


def bold_sans(text: str) -> str:
    """OFFICIAL_SWORDSMITH -> 𝗢𝗙𝗙𝗜𝗖𝗜𝗔𝗟_𝗦𝗪𝗢𝗥𝗗𝗦𝗠𝗜𝗧𝗛"""
    out = []
    for ch in text:
        if "A" <= ch <= "Z":
            out.append(chr(0x1D5D4 + ord(ch) - 65))
        elif "a" <= ch <= "z":
            out.append(chr(0x1D5EE + ord(ch) - 97))
        elif "0" <= ch <= "9":
            out.append(chr(0x1D7EC + ord(ch) - 48))
        else:
            out.append(ch)
    return "".join(out)


def community_html(name: str, link: str = "") -> str:
    if not name:
        return ""
    body = html.escape(bold_sans(name))
    return f'<a href="{html.escape(link, quote=True)}">{body}</a>' if link else body


def render(template: str, ctx: dict[str, str], *, escaped: frozenset[str] = frozenset({"community"})) -> str:
    """ctx values are plain text (escaped here) except keys in `escaped`, which are already html."""
    lines = []
    for line in template.split("\n"):
        keys = _TOKEN.findall(line)
        if any(not str(ctx.get(k, "")).strip() for k in keys):
            continue
        lines.append(_TOKEN.sub(lambda m: str(ctx[m.group(1)]) if m.group(1) in escaped
                                else html.escape(str(ctx[m.group(1)])), line))
    return "\n".join(lines)


def two(n: int) -> str:
    return f"{int(n):02d}"
