"""What the owner is currently typing for (in-memory, one slot per user)."""
from __future__ import annotations

_STATE: dict[int, dict] = {}


def set_(uid: int, mode: str, **data) -> None:
    _STATE[uid] = {"mode": mode, **data}


def get(uid: int) -> dict:
    return _STATE.get(uid) or {}


def mode(uid: int) -> str:
    return get(uid).get("mode", "")


def clear(uid: int) -> None:
    _STATE.pop(uid, None)
