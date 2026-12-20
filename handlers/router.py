"""One callback router + one input router, with the owner-only guard.

Everybody can open the menus and read the help (so the bot's features are visible to all),
but every action is limited to the owner(s) set in OWNER_ID."""
from __future__ import annotations

import logging
from typing import Awaitable, Callable

import config
import state

log = logging.getLogger("router")

# screens that only navigate / explain - visible to everyone
PUBLIC = {"home", "about", "help", "noop", "chm", "st", "pm", "close"}
LOCKED = "🔒 Only the owner can use this. You can look around, but not change anything."

CALLBACKS: dict[str, Callable[..., Awaitable]] = {}
INPUTS: dict[str, Callable[..., Awaitable]] = {}


def cb(*prefixes: str):
    def deco(fn):
        for p in prefixes:
            CALLBACKS[p] = fn
        return fn
    return deco


def inp(*modes: str):
    def deco(fn):
        for m in modes:
            INPUTS[m] = fn
        return fn
    return deco


async def on_callback(client, cq) -> None:
    prefix, _, rest = (cq.data or "").partition(":")
    fn = CALLBACKS.get(prefix)
    if fn is None:
        await _safe_answer(cq)
        return
    if prefix not in PUBLIC and not config.is_owner(cq.from_user.id):
        await _safe_answer(cq, LOCKED, True)
        return
    try:
        await fn(client, cq, rest.split(":") if rest else [])
    except Exception:
        log.exception("callback %s failed", cq.data)
        await _safe_answer(cq, "⚠️ Something went wrong - check the logs.", True)
        return
    await _safe_answer(cq)


async def _safe_answer(cq, text: str | None = None, alert: bool = False) -> None:
    try:
        await cq.answer(text, show_alert=alert)
    except Exception:
        pass            # already answered by the handler


async def on_input(client, message) -> None:
    """a non-command private message from the owner while a flow is waiting for it"""
    if not message.from_user or not config.is_owner(message.from_user.id):
        return
    st = state.get(message.from_user.id)
    fn = INPUTS.get(st.get("mode", ""))
    if fn is None:
        return
    try:
        await fn(client, message, st)
    except Exception:
        log.exception("input handler %s failed", st.get("mode"))
        await message.reply_text("⚠️ Something went wrong - check the logs.")


@cb("noop")
async def _noop(client, cq, args):
    return


@cb("close")
async def _close(client, cq, args):
    try:
        await cq.message.delete()
    except Exception:
        pass


@cb("del")
async def _del(client, cq, args):
    try:
        await cq.message.delete()
    except Exception:
        pass
