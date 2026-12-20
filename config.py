"""All configuration comes from environment variables (or a .env file)."""
from __future__ import annotations

import logging
import os

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # python-dotenv is optional
    pass


def _int(name: str, default: int = 0) -> int:
    raw = (os.environ.get(name) or "").strip()
    try:
        return int(raw)
    except ValueError:
        return default


def _ids(name: str) -> set[int]:
    out: set[int] = set()
    for part in (os.environ.get(name) or "").replace(",", " ").split():
        try:
            out.add(int(part))
        except ValueError:
            pass
    return out


# --- required ---------------------------------------------------------------
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
API_ID = _int("API_ID")
API_HASH = os.environ.get("API_HASH", "")
OWNER_IDS = _ids("OWNER_ID")                 # one id, or several separated by comma / space
DB_CHANNEL = _int("DB_CHANNEL")              # the channel you upload the episode files to
MAIN_CHANNEL = _int("MAIN_CHANNEL")          # the main channel that gets the "multi quality" post

# --- storage ----------------------------------------------------------------
DB_URI = os.environ.get("DB_URI", "")        # MongoDB URI. Empty = JSON file in DATA_DIR
DB_NAME = os.environ.get("DB_NAME", "autopost")
DATA_DIR = os.environ.get("DATA_DIR", "data")

# --- look & behaviour (all of these can also be changed from the bot's Settings) ---
COMMUNITY = os.environ.get("COMMUNITY", "OFFICIAL_SWORDSMITH")
COMMUNITY_LINK = os.environ.get("COMMUNITY_LINK", "")
PICS = os.environ.get("PICS", "").split()    # start-menu pictures (urls); empty = text menus
DEFAULT_THUMB = os.environ.get("DEFAULT_THUMB", "")            # fallback thumbnail for channel posts
DEFAULT_MAIN_THUMB = os.environ.get("DEFAULT_MAIN_THUMB", "")  # fallback thumbnail for main posts
POST_DELAY = _int("POST_DELAY", 45)          # seconds to wait for the other qualities before posting
STICKER = os.environ.get("STICKER", "CAACAgUAAxkBAAExNEhrJ1t1UGg12GuG_aFr3vrrIWd8vQACSx0AAoyeSFTjKTb0jwUTuD0E")  # sent after each post
FILE_CAPTION = os.environ.get("FILE_CAPTION", "<b><blockquote>{filename}</blockquote></b>")
PORT = _int("PORT", 0)                       # >0 starts a tiny health server (Heroku/Koyeb/Render)
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=LOG_LEVEL)
logging.getLogger("pyrogram").setLevel(logging.WARNING)


def is_owner(user_id: int | None) -> bool:
    return user_id is not None and user_id in OWNER_IDS
