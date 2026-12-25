"""Máy trạng thái Run: mọi thay đổi trạng thái và tiền đều đi qua `_move`.

Quy tắc khoá: ai đổi trạng thái phải giữ khoá dòng `run.runs` (SELECT FOR UPDATE).
Accept, result, cancel, hết hạn và mất kết nối tới cùng lúc thì ai giữ khoá trước thắng,
người sau thấy trạng thái mới và bị từ chối. Trạng thái, bút toán sổ cái và sự kiện SSE
commit trong cùng một transaction; khung WSS chỉ gửi sau khi commit.
"""

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ... import settings
from ..billing.repository import SqlRepository
from ..host.access import lock_live_host
from ..host.relay import Connection, Relay
from ..ledger import Ledger, on_run_state
from ..registry.versions import output_schema
from ..rental.access import RunnableRental, cancel_charge_percent, rental_for_run
from ..review.store import ReviewError
from .contract import HOST_FRAMES, TRANSITIONS, fingerprint, frame, matches, storable
from .models import ACTIVE_STATUSES, HostEvent, Run, RunEvent

audit = logging.getLogger("agenthub.audit.run")
# Mã host được phép báo khi run hỏng; mã khác quy về adapter_failed.
HOST_FAILURES = {"adapter_failed", "invalid_output", "internal_error"}


def snapshot(run: Run) -> dict[str, Any]:
    """Schema `Run` trong OpenAPI. Không lộ host, lease hay seq cho người thuê."""
    view: dict[str, Any] = {
        "run_id": str(run.id),
        "rental_id": str(run.rental_id),
        "state": run.status,
        "payment_status": run.payment_status,
        "started_at": run.started_at.isoformat() if run.started_at else None,
    }
    for name in ("progress", "output", "error"):
        if (value := getattr(run, name)) is not None:
            view[name] = value
    return view


def _publish(db: Session, run: Run) -> None:
    db.flush()
    last = db.scalar(select(func.max(RunEvent.seq)).where(RunEvent.run_id == run.id))
    db.add(RunEvent(run_id=run.id, seq=(last or 0) + 1, snapshot=snapshot(run)))
    db.flush()


def _move(db: Session, run: Run, state: str, error: str | None = None) -> None:
    previous = run.status
    if state not in TRANSITIONS.get(previous, ()):
        raise RuntimeError(f"Illegal transition {previous} -> {state}")
    run.status = state
    run.error = error
    if state not in ACTIVE_STATUSES:
        run.finished_at = datetime.now(UTC)
        percent = 0
        if state == "cancelled" and previous in ("accepted", "running"):
            percent = cancel_charge_percent(db, run.rental_id)
        entry = on_run_state(
            Ledger(SqlRepository(db)), run.id, state, cancel_charge_percent=percent
        )
        run.payment_status = "captured" if entry.kind == "capture" else "released"
    _publish(db, run)
    audit.info(
        "Run state run_id=%s rental_id=%s from=%s to=%s error=%s payment=%s",
        run.id,
        run.rental_id,
        previous,
        state,
        error,
        run.payment_status,
    )


def _lock(db: Session, run_id: UUID) -> Run | None:
    return db.scalar(
        select(Run)
        .where(Run.id == run_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _next_seq(run: Run) -> int:
    run.relay_seq += 1
    return run.relay_seq


# --- Người thuê ---------------------------------------------------------------


def _by_key(db: Session, renter: UUID, key: UUID) -> Run | None:
    return db.scalar(
        select(Run).where(Run.renter_user_id == renter, Run.idempotency_key == str(key))
    )


def _replay(run: Run, request_hash: str) -> dict[str, Any]:
    if run.request_hash != request_hash:
        raise ReviewError(
            409, "idempotency_conflict", "Idempotency-Key reused with another request"
        )
    return run.response


def create_run(
    db: Session,
    relay: Relay,
    renter: UUID,
    rental_id: UUID,
    payload: dict[str, Any],
    key: UUID,
) -> dict[str, Any]:
    request_hash = fingerprint({"rental_id": str(rental_id), "input": payload})
    existing = _by_key(db, renter, key)
    if existing is not None:
        return _replay(existing, request_hash)

    rental = rental_for_run(db, rental_id, renter)
    size = len(json.dumps(payload, ensure_ascii=False).encode(errors="replace"))
    if size > settings.MAX_INPUT_BYTES:
        raise ReviewError(413, "payload_too_large", "Input is too large")
    if not matches(rental.input_schema, payload):
        raise ReviewError(422, "invalid_request", "Input does not match the agent")

    run = Run(
        rental_id=rental_id,
        renter_user_id=renter,
        idempotency_key=str(key),
        request_hash=request_hash,
        agent_version_digest=rental.digest,
    )
    db.add(run)
    try:
        db.flush()
    except IntegrityError:
        # Request song song cùng key đã commit trước: trả lại đúng kết quả của nó.
        db.rollback()
        existing = _by_key(db, renter, key)
        if existing is None:
            raise
        return _replay(existing, request_hash)

    # BR-42: giữ tiền xong mới được giao cho máy, cùng transaction với run.
    on_run_state(Ledger(SqlRepository(db)), run.id, "created", rental.terms)
    db.refresh(run)
    run.payment_status = "held"
    _publish(db, run)

    connection = _assign(db, relay, run, rental)
    offer = None
    if connection is not None:
        offer = frame(
            "run.offer",
            run.id,
            _next_seq(run),
            lease_id=str(run.lease_id),
            rental_id=str(rental_id),
            idempotency_key=str(uuid4()),
            offer_expires_at=run.offer_expires_at.isoformat(),
            deadline_at=run.deadline_at.isoformat(),
            agent_version_digest=rental.digest,
            input=payload,
            connector_capabilities=[],
        )
    run.response = response = snapshot(run)
    run_id = run.id
    db.commit()

    if offer is not None and not connection.send_from_thread(offer):
        run = _lock(db, run_id)
        if run.status == "offered":
            _move(db, run, "unavailable", "host_offline")
            run.response = response = snapshot(run)
        db.commit()
    return response


def _assign(
    db: Session, relay: Relay, run: Run, rental: RunnableRental
) -> Connection | None:
    """Chọn máy còn chỗ (BR-19) và chuyển run sang offered, hoặc unavailable."""
    busy = False
    # Thứ tự cố định để hai request không khoá chéo các host của nhau.
    for connection in sorted(relay.serving(rental.digest), key=lambda c: c.host_id):
        if not lock_live_host(db, connection.host_id):
            continue
        active = db.scalars(
            select(Run.agent_version_digest).where(
                Run.host_id == connection.host_id, Run.status.in_(ACTIVE_STATUSES)
            )
        ).all()
        if (
            len(active) >= settings.MAX_PARALLEL_TASKS
            or active.count(rental.digest) >= rental.max_concurrent_runs
        ):
            busy = True
            continue
        now = datetime.now(UTC)
        run.host_id = connection.host_id
        run.host_session_id = connection.session_id
        run.lease_id = uuid4()
        run.offer_expires_at = now + timedelta(seconds=settings.TASK_ACCEPT_SECONDS)
        # Agent luôn có đủ timeoutSeconds của manifest dù máy accept ở giây cuối.
        run.deadline_at = run.offer_expires_at + timedelta(
            seconds=rental.timeout_seconds
        )
        _move(db, run, "offered")
        return connection
    _move(db, run, "unavailable", "offer_rejected" if busy else "host_offline")
    return None


def owned_run(db: Session, run_id: UUID, renter: UUID) -> Run:
    """BR-28: run của người khác trả lời y như không tồn tại."""
    run = db.get(Run, run_id)
    if run is None or run.renter_user_id != renter:
        raise ReviewError(404, "not_found", "Run not found")
    return run


def cancel_run(db: Session, relay: Relay, renter: UUID, run_id: UUID) -> dict[str, Any]:
    owned_run(db, run_id, renter)
    run = _lock(db, run_id)
    if run.status == "cancelled":
        return snapshot(run)
    _expire(db, run)  # Đã quá hạn thì là hết giờ, không phải huỷ có thu phí.
    if "cancelled" not in TRANSITIONS.get(run.status, ()):
        db.commit()
        raise ReviewError(409, "conflict", "Run already finished")
    _move(db, run, "cancelled", "cancelled")
    message = frame("run.cancel", run.id, _next_seq(run), lease_id=str(run.lease_id))
    connection = relay.get(run.host_id, run.host_session_id)
    view = snapshot(run)
    db.commit()
    if connection is not None:
        # Lease đã bị khoá trong DB nên mất khung này cũng không làm kết quả lọt vào.
        connection.send_from_thread(message)
    return view


def is_finished(db: Session, run_id: UUID) -> bool:
    status = db.scalar(select(Run.status).where(Run.id == run_id))
    return status not in TRANSITIONS


def events_after(db: Session, run_id: UUID, seq: int) -> list[tuple[int, dict]]:
    rows = db.execute(
        select(RunEvent.seq, RunEvent.snapshot)
        .where(RunEvent.run_id == run_id, RunEvent.seq > seq)
        .order_by(RunEvent.seq)
    )
    return [tuple(row) for row in rows]


# --- Máy developer ------------------------------------------------------------


def handle_host_frame(
    db: Session, host_id: UUID, session_id: UUID, message: dict[str, Any]
) -> dict[str, Any] | None:
    """Xử lý một khung run.* đã đúng schema, commit, rồi trả khung trả lời."""
    if message["type"] == "run.ack":
        return None  # Không ACK một ACK.
    run_id, event_id = UUID(message["run_id"]), UUID(message["event_id"])

    # Khoá host trước run, cùng thứ tự với _assign, để thu hồi đã commit là chặn được ngay.
    live = lock_live_host(db, host_id)
    run = _lock(db, run_id)
    if run is None or run.host_id != host_id:
        return frame(
            "error", None, 1, code="not_found", message=f"Unknown run, event {event_id}"
        )

    def refuse(code: str, text: str) -> dict[str, Any]:
        reply = frame(
            "error",
            run.id,
            _next_seq(run),
            code=code,
            message=f"{text}, event {event_id}",
        )
        db.commit()
        return reply

    if not live:
        return refuse("device_revoked", "Device was revoked")
    if message["type"] not in HOST_FRAMES:
        return refuse("invalid_frame", "Hosts cannot send this frame")
    if UUID(message["lease_id"]) != run.lease_id:
        return refuse("lease_expired", "Wrong lease")

    seen = db.get(HostEvent, (run_id, event_id))
    if seen is not None:
        if seen.frame_hash != fingerprint(message):
            return refuse("invalid_sequence", "Event id reused with other content")
        return seen.ack  # Gửi lặp: trả ACK cũ, không làm lại việc.
    if message["seq"] <= run.host_seq:
        return refuse("invalid_sequence", "Stale sequence")

    _expire(db, run)
    refusal = _apply(db, run, session_id, message)
    if refusal is not None:
        return refuse(*refusal)

    run.host_seq = message["seq"]
    ack = frame(
        "run.ack",
        run.id,
        _next_seq(run),
        lease_id=str(run.lease_id),
        ack_event_id=str(event_id),
    )
    db.add(
        HostEvent(
            run_id=run_id, event_id=event_id, frame_hash=fingerprint(message), ack=ack
        )
    )
    db.commit()
    return ack


def _apply(
    db: Session, run: Run, session_id: UUID, message: dict[str, Any]
) -> tuple[str, str] | None:
    """Áp dụng khung lên run; trả (mã lỗi, lý do) nếu khung không hợp lệ lúc này."""
    kind, state = message["type"], run.status
    if kind == "run.cancelled" and state == "cancelled":
        return None  # Máy báo đã dừng; tiền và trạng thái đã chốt lúc huỷ.
    if state not in ACTIVE_STATUSES:
        code = {"cancelled": "cancelled", "timed_out": "timed_out"}.get(
            state, "lease_expired"
        )
        return code, "Run already finished"
    if run.host_session_id != session_id:
        return "lease_expired", "Lease belongs to another session"

    if state == "offered" and kind == "run.accept":
        _move(db, run, "accepted")
    elif state == "offered" and kind == "run.reject":
        _move(db, run, "unavailable", "offer_rejected")
    elif state == "accepted" and kind == "run.started":
        run.started_at = datetime.now(UTC)
        _move(db, run, "running")
    elif state == "running" and kind == "run.progress":
        if not storable(message.get("message")):
            return "invalid_frame", "Unsupported characters in progress"
        run.progress = {"percent": message["percent"]}
        if message.get("message"):
            run.progress["message"] = message["message"]
        _publish(db, run)
    elif state == "running" and kind == "run.result":
        # BR-4: chỉ thu tiền khi kết quả đạt outputSchema đã công bố.
        if matches(output_schema(db, run.agent_version_digest), message["output"]):
            run.output = message["output"]
            _move(db, run, "succeeded")
        else:
            _move(db, run, "failed", "invalid_output")
    elif state in ("accepted", "running") and kind == "run.failed":
        if message["code"] == "timed_out":
            _move(db, run, "timed_out", "timed_out")
        else:
            code = message["code"]
            _move(
                db, run, "failed", code if code in HOST_FAILURES else "adapter_failed"
            )
    else:
        return "conflict", f"{kind} is not allowed while {state}"
    return None


# --- Hết hạn, mất kết nối, khởi động lại ---------------------------------------


def _expire(db: Session, run: Run) -> None:
    """Đồng hồ của relay quyết định, tính ở lúc đã giữ khoá."""
    now = datetime.now(UTC)
    if run.status == "offered" and run.offer_expires_at <= now:
        _move(db, run, "unavailable", "offer_expired")
    elif run.status in ("accepted", "running") and run.deadline_at <= now:
        _move(db, run, "timed_out", "timed_out")


def _lose_host(db: Session, run: Run) -> None:
    if run.status == "offered":
        _move(db, run, "unavailable", "host_offline")
    elif run.status in ("accepted", "running"):
        _move(db, run, "interrupted", "interrupted")


def _each(db: Session, condition, action: Callable[[Session, Run], None]) -> None:
    """Mỗi run một transaction: một run lỗi không giữ các run khác lại."""
    run_ids = db.scalars(
        select(Run.id).where(Run.status.in_(ACTIVE_STATUSES), condition)
    ).all()
    db.commit()
    for run_id in run_ids:
        try:
            action(db, _lock(db, run_id))
            db.commit()
        except Exception:
            db.rollback()
            audit.exception("Could not settle run_id=%s", run_id)


def expire_overdue(db: Session) -> None:
    now = datetime.now(UTC)
    _each(
        db,
        or_(
            (Run.status == "offered") & (Run.offer_expires_at <= now),
            (Run.status != "offered") & (Run.deadline_at <= now),
        ),
        _expire,
    )


def session_lost(db: Session, session_id: UUID) -> None:
    _each(db, Run.host_session_id == session_id, _lose_host)


def recover_after_restart(db: Session) -> None:
    """Mọi phiên WSS chết cùng tiến trình cũ, nên run đang mở không còn máy nào giữ."""
    _each(db, Run.id.is_not(None), _lose_host)
