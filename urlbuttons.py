"""Parse the owner's URL-button list:

    Text - https://a.com
    Text 1 - https://a.com - style:green | Text 2 - https://b.com
Up to 3 buttons per row.  Colours: green / blue / red."""
from __future__ import annotations

import re

MAX_PER_ROW, MAX_ROWS = 3, 10
STYLES = {"green", "blue", "red"}
_PART = re.compile(r"^(?P<t>.+?)\s+[-–—]\s+(?P<u>\S+?)(?:\s+[-–—]\s+style\s*:\s*(?P<s>\w+))?$", re.I)
_URL = re.compile(r"^(?:https?://|tg://)\S+$", re.I)


def normalize_url(u: str) -> str | None:
    u = u.strip()
    if re.match(r"^(?:t|telegram)\.me/", u, re.I) or re.match(r"^[\w-]+(\.[\w-]+)+(/\S*)?$", u):
        u = "https://" + u
    return u if _URL.match(u) else None


def parse(text: str) -> tuple[list[list[dict]], list[str]]:
    """-> (rows of {"t","u","s"}, problems)"""
    rows: list[list[dict]] = []
    errors: list[str] = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        row = []
        for part in re.split(r"\s*\|\s*", line):
            m = _PART.match(part.strip())
            url = normalize_url(m.group("u")) if m else None
            style = (m.group("s") or "").lower() if m else ""
            if not m or not url:
                errors.append(f"can't read: {line[:50]}")
                row = []
                break
            if style and style not in STYLES:
                errors.append(f"unknown colour '{style}' (use green, blue or red)")
                row = []
                break
            label = m.group("t").strip()
            if len(label) > 60:
                errors.append(f"button text too long: {label[:30]}…")
                row = []
                break
            row.append({"t": label, "u": url, "s": style})
        if row:
            if len(row) > MAX_PER_ROW:
                errors.append(f"max {MAX_PER_ROW} buttons in a row")
            else:
                rows.append(row)
    if len(rows) > MAX_ROWS:
        errors.append(f"max {MAX_ROWS} rows")
    return rows, errors
