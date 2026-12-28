"""WebSocket hub with targeted delivery and forced disconnect."""
from __future__ import annotations
import asyncio
import json
from typing import Any
from fastapi import WebSocket


class Hub:
    def __init__(self) -> None:
        self._clients: dict[int, set[WebSocket]] = {}
        self._lock = asyncio.Lock()
        self.last_send: list[tuple[list[int], str]] = []

    async def connect(self, user_id: int, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._clients.setdefault(user_id, set()).add(ws)

    async def disconnect(self, user_id: int, ws: WebSocket) -> None:
        async with self._lock:
            if user_id in self._clients:
                self._clients[user_id].discard(ws)
                if not self._clients[user_id]:
                    del self._clients[user_id]

    def connected_ids(self) -> list[int]:
        return list(self._clients.keys())

    async def force_disconnect(self, user_id: int) -> None:
        async with self._lock:
            sockets = list(self._clients.get(user_id, ()))
            self._clients.pop(user_id, None)
        for ws in sockets:
            try:
                await ws.close(code=4403)
            except Exception:
                pass

    async def send_to(self, user_ids: list[int] | set[int], event: str, payload: dict[str, Any]) -> None:
        ids = sorted({int(u) for u in user_ids})
        self.last_send.append((ids, event))
        if len(self.last_send) > 50:
            self.last_send = self.last_send[-50:]
        message = json.dumps({"event": event, "data": payload}, ensure_ascii=False)
        async with self._lock:
            targets: list[WebSocket] = []
            for uid in ids:
                targets.extend(self._clients.get(uid, ()))
        for ws in targets:
            try:
                await ws.send_text(message)
            except Exception:
                pass

    async def broadcast_all(self, event: str, payload: dict[str, Any]) -> None:
        async with self._lock:
            ids = list(self._clients.keys())
        await self.send_to(ids, event, payload)


hub = Hub()
