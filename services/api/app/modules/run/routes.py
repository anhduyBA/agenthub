"""POST /v1/runs, đọc run, huỷ và luồng SSE cho người thuê."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from ...db import get_db
from ...http import ContractRoute
from ..review.routes import Principal, current_principal
from ..review.store import ReviewError
from . import service

POLL_SECONDS = 0.5
KEEPALIVE_SECONDS = 15


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rental_id: UUID
    input: dict[str, Any]


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid")


def renter(actor: Annotated[Principal, Depends(current_principal)]) -> Principal:
    if actor.role != "end_user":
        raise ReviewError(403, "forbidden", "End user access required")
    return actor


router = APIRouter(prefix="/v1/runs", route_class=ContractRoute)
Db = Annotated[Session, Depends(get_db)]
Renter = Annotated[Principal, Depends(renter)]
Key = Annotated[UUID, Header(alias="Idempotency-Key")]


@router.post("", operation_id="createRun", status_code=202)
def create_run(
    body: RunRequest, actor: Renter, db: Db, key: Key, request: Request
) -> dict[str, Any]:
    return service.create_run(
        db, request.app.state.relay, actor.user_id, body.rental_id, body.input, key
    )


@router.get("/{id}", operation_id="getRun")
def get_run(id: UUID, actor: Renter, db: Db) -> dict[str, Any]:
    return service.snapshot(service.owned_run(db, id, actor.user_id))


@router.post("/{id}/cancel", operation_id="cancelRun", status_code=202)
def cancel_run(
    id: UUID,
    body: Empty,
    actor: Renter,
    db: Db,
    # Huỷ vốn idempotent theo run: gọi lại trả cùng trạng thái, không thu thêm.
    key: Key,
    request: Request,
) -> dict[str, Any]:
    return service.cancel_run(db, request.app.state.relay, actor.user_id, id)


@router.get("/{id}/events", operation_id="runEvents")
def run_events(
    id: UUID,
    actor: Renter,
    db: Db,
    last_event_id: Annotated[int, Header(alias="Last-Event-ID", ge=0)] = 0,
) -> StreamingResponse:
    service.owned_run(db, id, actor.user_id)
    bind = db.get_bind()
    db.close()  # Không giữ một kết nối DB suốt luồng SSE.

    def read(after: int) -> tuple[bool, list[tuple[int, dict]]]:
        with Session(bind) as session:
            # Đọc trạng thái trước: đã kết thúc thì danh sách sự kiện sau đó là đủ.
            finished = service.is_finished(session, id)
            return finished, service.events_after(session, id, after)

    async def stream() -> AsyncIterator[str]:
        seq, idle = last_event_id, 0.0
        # ponytail: đọc DB mỗi 0,5 giây; đông người xem thì đổi sang LISTEN/NOTIFY.
        while True:
            finished, events = await run_in_threadpool(read, seq)
            for seq, view in events:
                data = json.dumps(view, ensure_ascii=False)
                yield f"id: {seq}\nevent: run\ndata: {data}\n\n"
            if finished:
                return
            idle = 0.0 if events else idle + POLL_SECONDS
            if idle >= KEEPALIVE_SECONDS:
                idle = 0.0
                yield ": keepalive\n\n"
            await asyncio.sleep(POLL_SECONDS)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
