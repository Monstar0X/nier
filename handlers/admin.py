"""/stats and /broadcast."""
from __future__ import annotations

import asyncio
import logging

import config
import prefs
import ui
from helpers import ctx, flood_secs, uptime
from store import db
from . import router
from .router import cb

log = logging.getLogger("admin")


async def _stats_text() -> str:
    eps = await db.all("episodes")
    return ui.bq(ui.sc("📊 stats\n\n") +
                 ui.sc("◈ users: ") + f"<b>{await db.count('users')}</b>\n" +
                 ui.sc("◈ anime channels: ") + f"<b>{len(await prefs.all_channels())}</b>\n" +
                 ui.sc("◈ episodes tracked: ") + f"<b>{len(eps)}</b>\n" +
                 ui.sc("◈ waiting to post: ") + f"<b>{sum(1 for e in eps if e.get('dirty'))}</b>\n" +
                 ui.sc("◈ uptime: ") + f"<b>{uptime(__import__('time').time() - ctx.started)}</b>")


@cb("stats")
async def cb_stats(client, cq, args):
    await ui.edit(cq.message, await _stats_text(), ui.kb([ui.btn("🔄 Refresh", "stats", raw=False), ui.btn("⬅ Back", "home", raw=False)]))


async def on_stats(client, message) -> None:
    if not config.is_owner(message.from_user.id):
        await message.reply_text(router.LOCKED)
        return
    await message.reply_text(await _stats_text())


async def on_broadcast(client, message) -> None:
    if not config.is_owner(message.from_user.id):
        await message.reply_text(router.LOCKED)
        return
    src = message.reply_to_message
    if src is None:
        await message.reply_text(ui.bq(ui.sc("↩️ reply to the message you want to broadcast with /broadcast")))
        return
    users = await db.all("users")
    status = await message.reply_text(ui.bq(ui.sc(f"📣 sending to {len(users)} users…")))
    ok = bad = 0
    for u in users:
        try:
            await src.copy(u["id"])
            ok += 1
        except Exception as e:
            if type(e).__name__ == "FloodWait":
                await asyncio.sleep(flood_secs(e) + 1)
                try:
                    await src.copy(u["id"])
                    ok += 1
                    continue
                except Exception:
                    pass
            bad += 1
        await asyncio.sleep(0.05)
    await status.edit_text(ui.bq(ui.sc(f"✅ broadcast done\nsent: {ok}\nfailed: {bad}")))
