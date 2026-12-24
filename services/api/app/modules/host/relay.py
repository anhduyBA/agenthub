"""Các kết nối WSS đang mở, giữ trong bộ nhớ của tiến trình API.

ponytail: một worker uvicorn. Muốn chạy nhiều worker thì tách relay thành service riêng
(services/runner) và chuyển khung qua Redis pub/sub. Trạng thái run và lease vẫn nằm
trong Postgres nên không phải đổi.
"""

import asyncio
import json
import logging
from threading import Lock
from uuid import UUID, uuid4

from fastapi import WebSocket

logger = logging.getLogger("agenthub.relay")
SEND_TIMEOUT_SECONDS = 5


class Connection:
    def __init__(self, ws: WebSocket, host_id: UUID):
        self.ws = ws
        self.host_id = host_id
        self.session_id = uuid4()
        self.digests: frozenset[str] = frozenset()
        self.closed = False
        self.loop = asyncio.get_running_loop()
        # Mã đóng do nơi khác yêu cầu: 4403 bị thu hồi, 4409 bị kết nối mới thay.
        self.kicked: asyncio.Future[int] = self.loop.create_future()
        self._send_lock = asyncio.Lock()

    async def send(self, frame: dict) -> bool:
        """False khi chắc chắn không giao được; người gọi quyết định trạng thái run."""
        async with self._send_lock:
            if self.closed:
                return False
            try:
                await self.ws.send_text(json.dumps(frame, ensure_ascii=False))
            except Exception:
                logger.info("Send failed host_id=%s", self.host_id)
                return False
            return True

    def send_from_thread(self, frame: dict) -> bool:
        future = asyncio.run_coroutine_threadsafe(self.send(frame), self.loop)
        try:
            return future.result(SEND_TIMEOUT_SECONDS)
        except TimeoutError:
            future.cancel()
            return False

    def _kick(self, code: int) -> None:
        if not self.kicked.done():
            self.kicked.set_result(code)

    def kick(self, code: int) -> None:
        self.loop.call_soon_threadsafe(self._kick, code)


class Relay:
    def __init__(self):
        self._connections: dict[UUID, Connection] = {}
        self._lock = Lock()

    def register(self, connection: Connection) -> None:
        """Mỗi máy một kết nối: kết nối mới thay kết nối cũ."""
        with self._lock:
            old = self._connections.get(connection.host_id)
            self._connections[connection.host_id] = connection
        if old is not None:
            old.kick(4409)

    def unregister(self, connection: Connection) -> None:
        with self._lock:
            if self._connections.get(connection.host_id) is connection:
                del self._connections[connection.host_id]

    def get(self, host_id: UUID, session_id: UUID | None = None) -> Connection | None:
        with self._lock:
            connection = self._connections.get(host_id)
        if connection and session_id not in (None, connection.session_id):
            return None
        return connection

    def serving(self, digest: str) -> list[Connection]:
        with self._lock:
            return [
                c
                for c in self._connections.values()
                if digest in c.digests and not c.closed
            ]
