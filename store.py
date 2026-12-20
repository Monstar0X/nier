"""Tiny document store: MongoDB when DB_URI is set, otherwise one JSON file (atomic writes).

Collections used: settings, channels, episodes, posts, pending, users, deletions.
Every document is a plain dict stored under a string key.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
from typing import Any

import config

log = logging.getLogger("store")


class Store:
    def __init__(self) -> None:
        self._data: dict[str, dict[str, dict]] = {}
        self._lock = asyncio.Lock()
        self._mongo = None
        self._path = ""

    async def init(self, path: str | None = None, uri: str | None = None) -> None:
        uri = config.DB_URI if uri is None else uri
        if uri:
            from motor.motor_asyncio import AsyncIOMotorClient

            self._mongo = AsyncIOMotorClient(uri)[config.DB_NAME]
            log.info("storage: MongoDB (%s)", config.DB_NAME)
            return
        os.makedirs(config.DATA_DIR, exist_ok=True)
        self._path = path or os.path.join(config.DATA_DIR, "data.json")
        if os.path.exists(self._path):
            try:
                with open(self._path, encoding="utf-8") as f:
                    self._data = json.load(f)
            except Exception as e:  # corrupt file: keep a copy, start clean
                log.error("could not read %s (%s) - starting empty", self._path, e)
                os.replace(self._path, self._path + ".broken")
        log.info("storage: JSON file %s", self._path)

    # -- json persistence -------------------------------------------------
    def _flush(self) -> None:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self._path) or ".", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False)
        os.replace(tmp, self._path)

    # -- api ------------------------------------------------------------------
    async def get(self, coll: str, key: Any) -> dict | None:
        key = str(key)
        if self._mongo is not None:
            doc = await self._mongo[coll].find_one({"_id": key})
            if doc:
                doc.pop("_id", None)
            return doc
        doc = self._data.get(coll, {}).get(key)
        return json.loads(json.dumps(doc)) if doc is not None else None

    async def put(self, coll: str, key: Any, doc: dict) -> None:
        key = str(key)
        if self._mongo is not None:
            await self._mongo[coll].replace_one({"_id": key}, dict(doc), upsert=True)
            return
        async with self._lock:
            self._data.setdefault(coll, {})[key] = json.loads(json.dumps(doc))
            await asyncio.to_thread(self._flush)

    async def update(self, coll: str, key: Any, patch: dict) -> dict:
        """merge `patch` into the document (creating it if needed) and return the result"""
        doc = await self.get(coll, key) or {}
        doc.update(patch)
        await self.put(coll, key, doc)
        return doc

    async def delete(self, coll: str, key: Any) -> None:
        key = str(key)
        if self._mongo is not None:
            await self._mongo[coll].delete_one({"_id": key})
            return
        async with self._lock:
            if self._data.get(coll, {}).pop(key, None) is not None:
                await asyncio.to_thread(self._flush)

    async def all(self, coll: str) -> list[dict]:
        if self._mongo is not None:
            out = []
            async for d in self._mongo[coll].find({}):
                d.pop("_id", None)
                out.append(d)
            return out
        return [json.loads(json.dumps(d)) for d in self._data.get(coll, {}).values()]

    async def count(self, coll: str) -> int:
        if self._mongo is not None:
            return await self._mongo[coll].count_documents({})
        return len(self._data.get(coll, {}))


db = Store()
