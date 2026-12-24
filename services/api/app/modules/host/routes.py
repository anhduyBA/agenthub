"""Ghép máy, danh sách máy và thu hồi (API-HST-01, 02, 03, 05)."""

import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ... import settings
from ...db import get_db
from ...http import ContractRoute
from ..review.routes import Principal, current_principal
from ..review.store import ReviewError
from . import presence
from .access import hash_secret
from .models import Host, PairingCode

audit = logging.getLogger("agenthub.audit.host")
# Không có 0/O, 1/I/L: người dùng gõ lại mã bằng tay. 10 ký tự khoảng 49 bit.
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_LENGTH = 10


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PairRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pairing_code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=100, pattern=r"\S")


class PairingCodeView(BaseModel):
    pairing_code: str
    expires_at: datetime


class PairedHost(BaseModel):
    host_id: UUID
    device_token: str


class HostView(BaseModel):
    host_id: UUID
    name: str
    online: bool


def developer(actor: Annotated[Principal, Depends(current_principal)]) -> Principal:
    if actor.role != "developer":
        raise ReviewError(403, "forbidden", "Developer access required")
    return actor


router = APIRouter(prefix="/v1/hosts", route_class=ContractRoute)
Db = Annotated[Session, Depends(get_db)]
Developer = Annotated[Principal, Depends(developer)]
Key = Annotated[UUID, Header(alias="Idempotency-Key")]


def _normalise(code: str) -> str:
    return code.replace("-", "").replace(" ", "").upper()


@router.post("/pairing-codes", operation_id="createPairingCode", status_code=201)
def create_pairing_code(
    body: Empty,
    actor: Developer,
    db: Db,
    # Như login: chỉ lưu băm nên không trả lại được mã cũ. Gọi lại thì cấp mã mới,
    # số mã còn hạn bị chặn bởi PAIRING_CODE_MAX_ACTIVE.
    key: Key,
) -> PairingCodeView:
    now = datetime.now(UTC)
    # Hai request song song của cùng developer phải đếm lần lượt.
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:owner, 0))"),
        {"owner": f"pairing:{actor.user_id}"},
    )
    active = db.scalar(
        select(func.count())
        .select_from(PairingCode)
        .where(
            PairingCode.developer_user_id == actor.user_id,
            PairingCode.used_at.is_(None),
            PairingCode.expires_at > now,
        )
    )
    if active >= settings.PAIRING_CODE_MAX_ACTIVE:
        raise ReviewError(409, "conflict", "Too many active pairing codes")
    code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
    expires_at = now + timedelta(minutes=settings.PAIRING_CODE_MINUTES)
    db.add(
        PairingCode(
            code_hash=hash_secret(code),
            developer_user_id=actor.user_id,
            expires_at=expires_at,
        )
    )
    db.commit()
    return PairingCodeView(pairing_code=f"{code[:5]}-{code[5:]}", expires_at=expires_at)


@router.post("/pair", operation_id="pairHost", status_code=201)
def pair_host(body: PairRequest, db: Db, key: Key) -> PairedHost:
    row = db.scalar(
        select(PairingCode)
        .where(PairingCode.code_hash == hash_secret(_normalise(body.pairing_code)))
        .with_for_update()
    )
    now = datetime.now(UTC)
    if row is not None and row.used_at is not None:
        # Mất response thì tạo mã mới: token gốc không được lưu nên không trả lại được.
        raise ReviewError(409, "conflict", "Pairing code already used")
    if row is None or row.expires_at <= now:
        raise ReviewError(401, "unauthorized", "Invalid or expired pairing code")
    row.used_at = now
    token = secrets.token_urlsafe(32)
    host = Host(
        developer_user_id=row.developer_user_id,
        name=body.name.strip(),
        device_token_hash=hash_secret(token),
    )
    db.add(host)
    db.commit()
    audit.info("Host paired host_id=%s user_id=%s", host.id, host.developer_user_id)
    return PairedHost(host_id=host.id, device_token=token)


@router.get("", operation_id="listHosts")
def list_hosts(actor: Developer, db: Db) -> list[HostView]:
    hosts = db.scalars(
        select(Host)
        .where(Host.developer_user_id == actor.user_id, Host.revoked_at.is_(None))
        .order_by(Host.paired_at, Host.id)
    ).all()
    online = presence.online_hosts(h.id for h in hosts)
    return [HostView(host_id=h.id, name=h.name, online=h.id in online) for h in hosts]


@router.post("/{id}/revoke", operation_id="revokeHost")
def revoke_host(
    id: UUID, body: Empty, actor: Developer, db: Db, key: Key, request: Request
) -> HostView:
    host = db.scalar(
        select(Host)
        .where(Host.id == id, Host.developer_user_id == actor.user_id)
        .with_for_update()
    )
    if host is None:
        raise ReviewError(404, "not_found", "Host not found")
    if host.revoked_at is None:
        host.revoked_at = datetime.now(UTC)
        audit.info("Host revoked host_id=%s user_id=%s", host.id, actor.user_id)
    view = HostView(host_id=host.id, name=host.name, online=False)
    db.commit()
    # Đóng phiên sau commit: phiên WSS tự kết thúc các run đang giao cho máy.
    connection = request.app.state.relay.get(id)
    if connection is not None:
        connection.kick(4403)
    return view
