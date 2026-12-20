"""Delete delivered files after a while - survives restarts (the schedule is kept in the store)."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid

import ui
from store import db

log = logging.getLogger("autodelete")


def fmt(seconds: int) -> str:
    return f"{seconds // 3600}h" if seconds >= 3600 and seconds % 3600 == 0 else f"{max(1, seconds // 60)} min"


async def schedule(client, chat_id: int, mids: list[int], delay: int, notice_mid: int | None, again_url: str = "") -> None:
    doc = {"id": uuid.uuid4().hex, "chat": chat_id, "mids": mids, "at": time.time() + delay,
           "notice": notice_mid, "again": again_url}
    await db.put("deletions", doc["id"], doc)
    asyncio.create_task(_run(client, doc))


async def _run(client, doc: dict) -> None:
    await asyncio.sleep(max(0, doc["at"] - time.time()))
    try:
        await client.delete_messages(doc["chat"], doc["mids"])
    except Exception as e:
        log.debug("delete failed: %s", e)
    if doc.get("notice"):
        try:
            markup = ui.kb([ui.btn("♻️ Get Again", url=doc["again"], raw=False)]) if doc.get("again") else None
            await client.edit_message_text(doc["chat"], doc["notice"], ui.bq(ui.sc("🗑 the file was deleted to keep this chat clean.")),
                                           reply_markup=markup)
        except Exception:
            pass
    await db.delete("deletions", doc["id"])


async def restore(client) -> None:
    for doc in await db.all("deletions"):
        asyncio.create_task(_run(client, doc))
