import asyncio
import logging
import sys

from aiohttp import web
from pyrogram import Client, enums, idle

import autodelete
import config
import handlers
import pipeline
from helpers import ctx
from store import db

log = logging.getLogger("main")


async def health(_):
    return web.json_response({"ok": True})


async def amain() -> None:
    missing = [n for n, v in (("BOT_TOKEN", config.BOT_TOKEN), ("API_ID", config.API_ID), ("API_HASH", config.API_HASH),
                              ("OWNER_ID", config.OWNER_IDS), ("DB_CHANNEL", config.DB_CHANNEL)) if not v]
    if missing:
        sys.exit("Missing environment variables: " + ", ".join(missing))
    await db.init()

    app = Client("autopost-bot", api_id=config.API_ID, api_hash=config.API_HASH, bot_token=config.BOT_TOKEN,
                 in_memory=True, parse_mode=enums.ParseMode.HTML, workers=16)
    handlers.register(app)
    await app.start()
    me = await app.get_me()
    ctx.bot_id, ctx.bot_username = me.id, me.username
    log.info("started as @%s", me.username)

    for label, cid in (("DB_CHANNEL", config.DB_CHANNEL), ("MAIN_CHANNEL", config.MAIN_CHANNEL)):
        if not cid:
            continue
        try:
            await app.get_chat(cid)
        except Exception as e:
            log.error("%s %s is not reachable (%s) - add the bot as admin there and check the id", label, cid, e)
            await pipeline.notify(app, f"⚠️ I can't reach {label} <code>{cid}</code>. Add me as admin there and check the id.")

    runner = None
    if config.PORT:
        site = web.Application()
        site.add_routes([web.get("/", health)])
        runner = web.AppRunner(site)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", config.PORT).start()

    await autodelete.restore(app)
    await pipeline.resume(app)
    await pipeline.notify(app, "✅ <b>I'm alive.</b>")
    await idle()
    await app.stop()
    if runner:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(amain())
