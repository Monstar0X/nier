"""Pure logic: read a file name like  [S01EP12] overgeared [Hdrip] [Dual].mkv  and match it to a channel."""
from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

# display order of the quality buttons
QUALITY_ORDER = ["360p", "480p", "720p", "1080p", "1440p", "2160p", "HDRip"]
QUALITY_LABEL = {"HDRip": "HD-RIP"}

AUDIO_LABEL = {
    "dual": "Dual Audio",
    "multi": "Multi Audio",
    "sub": "Japanese [English Sub]",
    "dub": "English Dub",
    "jpn": "Japanese",
}
AUDIO_RANK = {"multi": 4, "dual": 3, "dub": 2, "sub": 1, "jpn": 0}
DEFAULT_AUDIO = "sub"

_EXT = re.compile(r"\.(mkv|mp4|avi|webm|m4v|mov|ts|flv)$", re.I)

_SE_PATTERNS = [
    re.compile(r"(?<![A-Za-z0-9])S(?P<s>\d{1,2})\s*[-_. ]?\s*(?:EP?|Episode)\s*\.?\s*(?P<e>\d{1,4})(?![0-9])", re.I),
    re.compile(r"(?<![A-Za-z0-9])Season\s*(?P<s>\d{1,2})\s*[-_. ]?\s*(?:EP?|Episode)\s*\.?\s*(?P<e>\d{1,4})(?![0-9])", re.I),
    re.compile(r"(?<![A-Za-z0-9])(?P<s>\d{1,2})x(?P<e>\d{2,4})(?![0-9A-Za-z])", re.I),
]
_EP_ONLY = re.compile(r"(?<![A-Za-z0-9])(?:EP?|Episode)\s*\.?\s*(?P<e>\d{1,4})(?![0-9A-Za-z])", re.I)

_BARE_EP = re.compile(r"\s-\s*(?P<e>\d{1,3})(?:v\d)?(?=\s|$|[\[(])")

_QUALITY = [
    ("2160p", re.compile(r"(?<![A-Za-z0-9])(2160p|4k|uhd)(?![A-Za-z0-9])", re.I)),
    ("1440p", re.compile(r"(?<![A-Za-z0-9])1440p(?![A-Za-z0-9])", re.I)),
    ("1080p", re.compile(r"(?<![A-Za-z0-9])1080p?(?![A-Za-z0-9])", re.I)),
    ("720p", re.compile(r"(?<![A-Za-z0-9])720p?(?![A-Za-z0-9])", re.I)),
    ("480p", re.compile(r"(?<![A-Za-z0-9])480p?(?![A-Za-z0-9])", re.I)),
    ("360p", re.compile(r"(?<![A-Za-z0-9])360p?(?![A-Za-z0-9])", re.I)),
    ("HDRip", re.compile(r"(?<![A-Za-z0-9])HD[\s._-]?RIP(?![A-Za-z0-9])", re.I)),
]

_AUDIO = [
    ("multi", re.compile(r"(?<![A-Za-z0-9])multi(?:[\s._-]?audio)?(?![A-Za-z0-9])", re.I)),
    ("dual", re.compile(r"(?<![A-Za-z0-9])dual(?:[\s._-]?audio)?(?![A-Za-z0-9])", re.I)),
    ("sub", re.compile(r"(?<![A-Za-z0-9])(?:e(?:ng(?:lish)?)?[\s._-]?sub(?:s|bed|title[sd]?)?|sub(?:s|bed)?|hardsub)(?![A-Za-z0-9])", re.I)),
    ("dub", re.compile(r"(?<![A-Za-z0-9])(?:eng(?:lish)?[\s._-]?dub(?:bed)?|dub(?:bed)?)(?![A-Za-z0-9])", re.I)),
    ("jpn", re.compile(r"(?<![A-Za-z0-9])(?:jap(?:anese)?|jpn)(?![A-Za-z0-9])", re.I)),
]

_NOISE = re.compile(
    r"(?<![A-Za-z0-9])(x26[45]|h\.?26[45]|hevc|avc|aac|ac3|flac|10[\s-]?bit|8[\s-]?bit|web[\s-]?dl|webrip|bluray|bdrip|"
    r"hdtv|dvdrip|batch|repack|proper)(?![A-Za-z0-9])", re.I)


@dataclass
class Parsed:
    title: str
    season: int
    episode: int
    quality: str | None
    audio: str
    raw: str


def quality_label(q: str) -> str:
    return QUALITY_LABEL.get(q, q)


def quality_sort_key(q: str) -> int:
    return QUALITY_ORDER.index(q) if q in QUALITY_ORDER else len(QUALITY_ORDER)


def audio_label(a: str) -> str:
    return AUDIO_LABEL.get(a, AUDIO_LABEL[DEFAULT_AUDIO])


def merge_audio(current: str | None, new: str | None) -> str:
    """several files of one episode may disagree - keep the 'richest' tag (multi > dual > dub > sub)"""
    if not current:
        return new or DEFAULT_AUDIO
    if not new:
        return current
    return new if AUDIO_RANK.get(new, 0) > AUDIO_RANK.get(current, 0) else current


def parse_filename(name: str) -> Parsed | None:
    """Returns None when no episode number can be found."""
    if not name:
        return None
    raw = name
    s = _EXT.sub("", name.strip())
    s = s.replace("_", " ")
    if " " not in s and s.count(".") >= 2:        # Name.S01E02.720p.Dual  ->  spaces
        s = s.replace(".", " ")

    season, episode, span = 1, None, None
    for pat in _SE_PATTERNS:
        m = pat.search(s)
        if m:
            season, episode, span = int(m.group("s")), int(m.group("e")), m.span()
            break
    if episode is None:
        m = _EP_ONLY.search(s)
        if m:
            episode, span = int(m.group("e")), m.span()
    if episode is None:
        m = _BARE_EP.search(s)                      # "[Group] Name - 05 (1080p)"
        if m:
            episode, span = int(m.group("e")), m.span()
    if episode is None:
        return None
    s = s[: span[0]] + " " + s[span[1]:]

    quality = None
    for q, pat in _QUALITY:
        if pat.search(s):
            quality = q
            s = pat.sub(" ", s)
            break

    audio = None
    for a, pat in _AUDIO:
        if pat.search(s):
            audio = audio or a
            s = pat.sub(" ", s)
    s = _NOISE.sub(" ", s)

    bracket_texts = re.findall(r"[\[(]([^\])]*)[\])]", s)
    s = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", s)
    title = re.sub(r"\s+", " ", s).strip(" -_.:|~")
    if not title:                                  # title was inside brackets: [Group] [Name]
        for t in bracket_texts:
            t = t.strip()
            if re.search(r"[A-Za-z]{3,}", t):
                title = t
                break
    if not title:
        return None
    return Parsed(title=title, season=season, episode=episode, quality=quality, audio=audio or DEFAULT_AUDIO, raw=raw)


# --------------------------------------------------------------------------------------
# titles / matching
# --------------------------------------------------------------------------------------
_EMOJI = re.compile("[\U00010000-\U0010ffff\u2600-\u27bf\u2b00-\u2bff\ufe0f\u200d]")
_DECOR = re.compile(
    r"\b(?:dual\s*audio|multi\s*audio|english\s*(?:dub|sub)\w*|eng\s*(?:dub|sub)\w*|hindi\s*dub\w*|official|channel|"
    r"anime|season\s*\d+|\d+(?:st|nd|rd|th)\s*season|s\d{1,2})\b", re.I)


def clean_title(title: str) -> str:
    """'🔥 Overgeared | Dual Audio [Ongoing]' -> 'Overgeared'  (used for matching and AniList search)"""
    t = _EMOJI.sub(" ", title or "")
    t = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", t)
    t = t.split("|")[0]
    t = _DECOR.sub(" ", t)
    t = re.sub(r"[^\w\s'’!?:,.&-]", " ", t)
    return re.sub(r"\s+", " ", t).strip(" -_.:")


def norm(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", clean_title(title).lower())


def score(a: str, b: str) -> float:
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    short, long_ = sorted((na, nb), key=len)
    if len(short) >= 5 and short in long_ and len(short) / len(long_) >= 0.6:
        return 0.93
    return SequenceMatcher(None, na, nb).ratio()


def match_channel(title: str, channels: list[dict], threshold: float = 0.78) -> dict | None:
    """best channel for a parsed title; None when nothing is close enough or two channels tie"""
    scored: list[tuple[float, dict]] = []
    for ch in channels:
        names = [ch.get("title") or "", ch.get("title_override") or ""] + list(ch.get("aliases") or [])
        best = max((score(title, n) for n in names if n), default=0.0)
        scored.append((best, ch))
    scored.sort(key=lambda x: x[0], reverse=True)
    if not scored or scored[0][0] < threshold:
        return None
    if len(scored) > 1 and scored[0][0] < 1.0 and scored[0][0] - scored[1][0] < 0.03:
        return None
    return scored[0][1]
