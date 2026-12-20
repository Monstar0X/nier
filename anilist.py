"""AniList lookup (genres + artwork). Failures never break posting - the bot just posts without that data."""
from __future__ import annotations

import asyncio
import logging

import aiohttp

import parser as fp

log = logging.getLogger("anilist")
URL = "https://graphql.anilist.co"
QUERY = """
query ($search: String) {
  Page(perPage: 6) {
    media(search: $search, type: ANIME, sort: SEARCH_MATCH) {
      id title { romaji english native } synonyms genres episodes status
      coverImage { extraLarge large } bannerImage trailer { id site }
    }
  }
}"""


def pick(results: list[dict], wanted: str) -> dict | None:
    best, best_score = None, 0.0
    for m in results or []:
        names = [m["title"].get("english"), m["title"].get("romaji")] + (m.get("synonyms") or [])
        s = max((fp.score(wanted, n) for n in names if n), default=0.0)
        if s > best_score:
            best, best_score = m, s
    return best if best_score >= 0.6 else None


async def lookup(title: str) -> dict | None:
    wanted = fp.clean_title(title)
    if not wanted:
        return None
    for attempt in range(3):
        try:
            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(timeout=timeout) as s:
                async with s.post(URL, json={"query": QUERY, "variables": {"search": wanted}}) as r:
                    if r.status == 429:
                        await asyncio.sleep(2 + attempt * 3)
                        continue
                    data = await r.json()
            m = pick(((data.get("data") or {}).get("Page") or {}).get("media") or [], wanted)
            if not m:
                return None
            return {
                "romaji": m["title"].get("romaji") or "",
                "english": m["title"].get("english") or "",
                "genres": m.get("genres") or [],
                "episodes": m.get("episodes"),
                "cover": (m.get("coverImage") or {}).get("extraLarge") or (m.get("coverImage") or {}).get("large") or "",
                "banner": m.get("bannerImage") or "",
                "trailer": ((m.get("trailer") or {}).get("id") or "") if ((m.get("trailer") or {}).get("site") or "").lower() == "youtube" else "",
            }
        except Exception as e:
            log.warning("anilist lookup failed for %r (%s)", wanted, e)
            await asyncio.sleep(1 + attempt)
    return None


async def fetch_image(url: str) -> bytes | None:
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s:
            async with s.get(url) as r:
                if r.status == 200:
                    return await r.read()
    except Exception as e:
        log.warning("image download failed %s (%s)", url, e)
    return None


# ------------------------------------------------------------------ 16:9 artwork
WIDE = (1280, 720)


def _compose_wide(cover: bytes) -> bytes | None:
    """blurred, darkened copy of the cover fills the 16:9 frame, the sharp cover sits in the middle"""
    try:
        import io

        from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    except Exception:
        return None
    try:
        im = Image.open(io.BytesIO(cover)).convert("RGB")
        w, h = WIDE
        bg = ImageOps.fit(im, WIDE, Image.LANCZOS, centering=(0.5, 0.3)).filter(ImageFilter.GaussianBlur(26))
        bg = ImageEnhance.Brightness(bg).enhance(0.55)
        fg = ImageOps.contain(im, (int(w * 0.9), h - 56), Image.LANCZOS)
        bg.paste(fg, ((w - fg.width) // 2, (h - fg.height) // 2))
        out = io.BytesIO()
        bg.save(out, "JPEG", quality=90)
        return out.getvalue()
    except Exception as e:
        log.warning("compose_wide failed: %s", e)
        return None


def _is_16x9(data: bytes) -> bool:
    try:
        import io

        from PIL import Image
        w, h = Image.open(io.BytesIO(data)).size
        return w >= 900 and 1.70 <= w / h <= 1.85
    except Exception:
        return False


async def wide_image(meta: dict) -> bytes | None:
    """a real 16:9 picture: the trailer frame when AniList has a YouTube trailer, else the cover composed into 16:9"""
    if not meta:
        return None
    if meta.get("trailer"):
        data = await fetch_image(f"https://img.youtube.com/vi/{meta['trailer']}/maxresdefault.jpg")
        if data and _is_16x9(data):
            return data
    if meta.get("cover"):
        cover = await fetch_image(meta["cover"])
        if cover:
            return await asyncio.to_thread(_compose_wide, cover)
    return None
