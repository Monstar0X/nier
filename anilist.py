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
      coverImage { extraLarge large } bannerImage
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
