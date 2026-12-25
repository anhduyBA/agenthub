"""Listing: developer đăng ký slug (POST /v1/agents), nộp manifest để duyệt và xem lại
các version đã nộp (/v1/agents/{id}/versions). Catalog công khai nằm ở router khác."""

from typing import Annotated, Any, Literal
from uuid import UUID

from agenthub_review import InvalidManifest, validate_manifest
from fastapi import APIRouter, Body, Depends, Header
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...db import get_db
from ..identity.directory import display_names
from ..review.routes import Principal, current_principal
from ..review.store import ReviewError
from .models import SLUG_PATTERN, Agent, AgentVersion


class AgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(max_length=40, pattern=SLUG_PATTERN)


class AgentView(BaseModel):
    agent_id: UUID
    slug: str
    author: str


class VersionView(BaseModel):
    agent_id: UUID
    version_id: UUID
    version: str
    digest: str
    status: Literal["pending", "approved", "rejected"]
    manifest: dict[str, Any]


class RegistryRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def route(request):
            try:
                return await handle(request)
            except ReviewError as exc:
                return JSONResponse(
                    {"code": exc.code, "message": exc.message}, status_code=exc.status
                )
            except RequestValidationError:
                return JSONResponse(
                    {"code": "invalid_request", "message": "Invalid listing request"},
                    status_code=422,
                )

        return route


router = APIRouter(prefix="/v1/agents", route_class=RegistryRoute)
Db = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
Key = Annotated[UUID, Header(alias="Idempotency-Key")]


def _developer_only(actor: Principal) -> None:
    if actor.role != "developer":
        raise ReviewError(403, "forbidden", "Developer access required")


def _conflict_on_replay(same_request: bool) -> None:
    if not same_request:
        raise ReviewError(
            409, "idempotency_conflict", "Idempotency-Key reused with another request"
        )


def _agent_view(db: Session, agent: Agent) -> AgentView:
    author = display_names(db, [agent.developer_user_id])[agent.developer_user_id]
    return AgentView(agent_id=agent.id, slug=agent.slug, author=author)


def _version_view(version: AgentVersion) -> VersionView:
    return VersionView(
        agent_id=version.agent_id,
        version_id=version.id,
        version=version.version,
        digest=version.digest,
        status=version.status,
        manifest=version.manifest,
    )


def _submitted_view(version: AgentVersion) -> VersionView:
    """Gửi lại nhận đúng kết quả lúc nộp: pending, kể cả khi đã duyệt xong."""
    return _version_view(version).model_copy(update={"status": "pending"})


def _agent_by_key(db: Session, developer_user_id: UUID, key: UUID) -> Agent | None:
    return db.scalar(
        select(Agent).where(
            Agent.developer_user_id == developer_user_id, Agent.idempotency_key == key
        )
    )


def _version_by_key(db: Session, agent_id: UUID, key: UUID) -> AgentVersion | None:
    return db.scalar(
        select(AgentVersion).where(
            AgentVersion.agent_id == agent_id, AgentVersion.idempotency_key == key
        )
    )


@router.post("", operation_id="createAgent", status_code=201)
def create_agent(body: AgentRequest, actor: Actor, db: Db, key: Key) -> AgentView:
    _developer_only(actor)
    existing = _agent_by_key(db, actor.user_id, key)
    if existing is not None:
        _conflict_on_replay(existing.slug == body.slug)
        return _agent_view(db, existing)

    agent = Agent(developer_user_id=actor.user_id, slug=body.slug, idempotency_key=key)
    try:
        # Savepoint: lỗi trùng chỉ huỷ INSERT này, không huỷ cả transaction.
        with db.begin_nested():
            db.add(agent)
    except IntegrityError:
        # Request song song cùng key đã ghi trước: trả agent của request đó.
        existing = _agent_by_key(db, actor.user_id, key)
        if existing is None:
            raise ReviewError(409, "conflict", "Slug already registered") from None
        _conflict_on_replay(existing.slug == body.slug)
        return _agent_view(db, existing)
    db.commit()
    return _agent_view(db, agent)


@router.get("/{id}/versions", operation_id="listVersions")
def list_versions(id: UUID, actor: Actor, db: Db) -> list[VersionView]:
    agent = db.get(Agent, id)
    owner = agent is not None and agent.developer_user_id == actor.user_id
    if agent is None or not (owner or actor.role == "admin"):
        raise ReviewError(404, "not_found", "Agent not found")
    versions = db.scalars(
        select(AgentVersion)
        .where(AgentVersion.agent_id == id)
        .order_by(AgentVersion.created_at.desc(), AgentVersion.id)
    )
    return [_version_view(version) for version in versions]


@router.post("/{id}/versions", operation_id="submitVersion", status_code=201)
def submit_version(
    id: UUID,
    manifest: Annotated[dict[str, Any], Body()],
    actor: Actor,
    db: Db,
    key: Key,
) -> VersionView:
    _developer_only(actor)
    agent = db.get(Agent, id)
    # Agent của developer khác trả lời y như agent không tồn tại.
    if agent is None or agent.developer_user_id != actor.user_id:
        raise ReviewError(404, "not_found", "Agent not found")
    try:
        digest = validate_manifest(manifest)
    except InvalidManifest as exc:
        raise ReviewError(422, "invalid_manifest", str(exc)) from None

    existing = _version_by_key(db, agent.id, key)
    if existing is not None:
        # Digest là hash chuẩn hoá của manifest: cùng digest nghĩa là cùng nội dung.
        _conflict_on_replay(existing.digest == digest)
        return _submitted_view(existing)
    if manifest["metadata"]["slug"] != agent.slug:
        raise ReviewError(422, "invalid_manifest", "Manifest slug must match the agent")
    if manifest["spec"]["connectors"]:
        # REVIEW.md: chưa bật Drive khi chưa có broker và màn hình đồng ý.
        raise ReviewError(422, "invalid_manifest", "Connectors are not available yet")

    version = AgentVersion(
        agent_id=agent.id,
        version=manifest["metadata"]["version"],
        digest=digest,
        manifest=manifest,
        status="pending",
        idempotency_key=key,
    )
    try:
        with db.begin_nested():
            db.add(version)
    except IntegrityError:
        existing = _version_by_key(db, agent.id, key)
        if existing is None:
            raise ReviewError(409, "conflict", "Version already submitted") from None
        _conflict_on_replay(existing.digest == digest)
        return _submitted_view(existing)
    db.commit()
    return _version_view(version)
