"""WSS /v1/hosts/session: máy developer tự kết nối ra và giữ kênh này (API-HST-07)."""

import asyncio
import logging
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ... import settings
from ...db import get_engine
from ..registry.versions import servable_digests
from ..run import service
from ..run.contract import frame, parse_frame
from . import presence
from .access import host_by_token
from .models import Host
from .relay import Connection, Relay

logger = logging.getLogger("agenthub.relay")
router = APIRouter()
POLICY_VIOLATION, TOO_BIG, OFFLINE = 1008, 1009, 4408


class Closed(Exception):
    def __init__(self, code: int):
        self.code = code


def _authenticate(token: str) -> tuple[UUID | None, bool]:
    with Session(get_engine()) as db:
        host = host_by_token(db, token)
        return (host.id, host.revoked_at is not None) if host else (None, False)


def _servable(host_id: UUID, digests: list[str]) -> frozenset[str] | None:
    with Session(get_engine()) as db:
        host = db.get(Host, host_id)
        if host.revoked_at is not None:
            return None
        return servable_digests(db, host.developer_user_id, digests)


def _handle(connection: Connection, message: dict) -> dict | None:
    with Session(get_engine()) as db:
        return service.handle_host_frame(
            db, connection.host_id, connection.session_id, message
        )


def _session_lost(session_id: UUID) -> None:
    with Session(get_engine()) as db:
        service.session_lost(db, session_id)


class HostSession:
    def __init__(self, ws: WebSocket, host_id: UUID, relay: Relay):
        self.ws = ws
        self.relay = relay
        self.connection = Connection(ws, host_id)
        self.host_seq = 0
        self.relay_seq = 0

    async def _receive(self, until: float) -> str:
        """Một khung text; quá hạn, bị ngắt hoặc sai kiểu thì ném Closed."""
        if self.connection.loop.time() >= until:
            raise Closed(OFFLINE)  # Khung khác dồn sẵn không được kéo dài phiên.
        receiving = asyncio.ensure_future(self.ws.receive())
        kicked = self.connection.kicked
        try:
            await asyncio.wait(
                {receiving, kicked},
                timeout=max(0, until - self.connection.loop.time()),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if kicked.done():
                raise Closed(kicked.result())
            if not receiving.done():
                raise Closed(OFFLINE)
            message = receiving.result()
        finally:
            receiving.cancel()
        if message["type"] == "websocket.disconnect":
            raise WebSocketDisconnect(message.get("code", 1005))
        text = message.get("text")
        if text is None:
            raise Closed(POLICY_VIOLATION)
        if len(text.encode()) > settings.MAX_FRAME_BYTES:
            raise Closed(TOO_BIG)
        return text

    async def _error(self, code: str, text: str) -> None:
        self.relay_seq += 1
        await self.connection.send(
            frame("error", None, self.relay_seq, code=code, message=text)
        )

    async def run(self) -> None:
        connection = self.connection
        now = connection.loop.time
        hello = parse_frame(
            await self._receive(now() + settings.HOST_HELLO_TIMEOUT_SECONDS)
        )
        if (
            hello is None
            or hello["type"] != "host.hello"
            or UUID(hello["host_id"]) != connection.host_id
        ):
            await self._error("invalid_frame", "Expected host.hello for this device")
            raise Closed(POLICY_VIOLATION)
        self.host_seq = hello["seq"]

        # Đăng ký trước khi đọc lại revoked_at: thu hồi xảy ra lúc nào cũng bị bắt,
        # hoặc ở đây hoặc qua kick().
        self.relay.register(connection)
        offered = hello["agent_version_digests"]
        digests = await run_in_threadpool(_servable, connection.host_id, offered)
        if digests is None:
            raise Closed(4403)
        if len(digests) < len(offered):
            await self._error(
                "not_found", f"{len(offered) - len(digests)} agent version(s) ignored"
            )
        await self._beat(digests)
        connection.digests = digests
        logger.info(
            "Host online host_id=%s session_id=%s agents=%d",
            connection.host_id,
            connection.session_id,
            len(digests),
        )

        until = now() + settings.PRESENCE_TTL_SECONDS
        while True:
            message = parse_frame(await self._receive(until))
            if message is None:
                await self._error("invalid_frame", "Frame does not match run v1")
            elif message["run_id"] is not None:
                reply = await run_in_threadpool(_handle, connection, message)
                if reply is not None:
                    if reply["run_id"] is None:
                        self.relay_seq += 1
                        reply["seq"] = self.relay_seq
                    await connection.send(reply)
            elif message["type"] == "error":
                logger.info(
                    "Host error host_id=%s code=%s", connection.host_id, message["code"]
                )
            elif message["type"] != "host.heartbeat":
                await self._error("invalid_frame", "Unexpected session frame")
            elif message["seq"] <= self.host_seq:
                await self._error("invalid_sequence", "Stale session sequence")
            else:
                # Chỉ heartbeat hợp lệ mới gia hạn; khung run không thay cho heartbeat.
                self.host_seq = message["seq"]
                until = now() + settings.PRESENCE_TTL_SECONDS
                await self._beat(connection.digests)

    async def _beat(self, digests: frozenset[str]) -> None:
        await run_in_threadpool(
            presence.beat, self.connection.host_id, self.connection.session_id, digests
        )

    async def finish(self) -> None:
        """Offline ngay và kết thúc các run đang giao cho đúng phiên này."""
        connection = self.connection
        connection.closed = True
        self.relay.unregister(connection)
        await run_in_threadpool(_session_lost, connection.session_id)
        await run_in_threadpool(
            presence.clear,
            connection.host_id,
            connection.session_id,
            connection.digests,
        )


@router.websocket("/v1/hosts/session")
async def host_session(ws: WebSocket) -> None:
    scheme, _, token = ws.headers.get("authorization", "").partition(" ")
    host_id, revoked = None, False
    if scheme.lower() == "bearer" and token:
        host_id, revoked = await run_in_threadpool(_authenticate, token)
    if host_id is None or revoked:
        code, status = ("device_revoked", 403) if revoked else ("unauthorized", 401)
        await ws.send_denial_response(
            JSONResponse({"code": code, "message": "Device rejected"}, status)
        )
        return

    await ws.accept()
    session = HostSession(ws, host_id, ws.app.state.relay)
    code = None
    try:
        await session.run()
    except Closed as closed:
        code = closed.code
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("Host session failed host_id=%s", host_id)
        code = 1011
    finally:
        # shield: tiến trình đang tắt vẫn phải kịp nhả tiền của run dở dang.
        await asyncio.shield(session.finish())
        logger.info("Host offline host_id=%s code=%s", host_id, code)
    if code is not None:
        try:
            await ws.close(code)
        except RuntimeError:
            pass  # Đầu kia đã đóng trước.
