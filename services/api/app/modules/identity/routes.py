"""API đăng nhập cho 3 tài khoản tạo sẵn: POST /v1/auth/login, GET /v1/auth/me."""

from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...db import get_db
from ..review.routes import Principal, current_principal
from ..review.store import ReviewError
from .models import User
from .passwords import hash_password, verify_password
from .tokens import issue_token


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str
    password: str = Field(min_length=1)


class Account(BaseModel):
    user_id: UUID
    role: Literal["end_user", "developer", "admin"]
    display_name: str


class LoginResult(BaseModel):
    access_token: str
    account: Account


class IdentityRoute(APIRoute):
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
                    {"code": "invalid_request", "message": "Invalid login request"},
                    status_code=422,
                )

        return route


@lru_cache
def _dummy_hash() -> str:
    return hash_password("timing-equalizer")


def _account(user: User) -> Account:
    return Account(user_id=user.id, role=user.role, display_name=user.display_name)


router = APIRouter(prefix="/v1/auth", route_class=IdentityRoute)
Db = Annotated[Session, Depends(get_db)]


@router.post("/login", operation_id="login")
def login(
    body: Credentials,
    db: Db,
    # Bắt buộc theo hợp đồng. Mỗi lần gọi vẫn cấp token mới: muốn trả lại token cũ
    # thì phải lưu token gốc, trái với việc DB chỉ giữ sha256.
    key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> LoginResult:
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    # Email không tồn tại vẫn chạy Argon2 để thời gian trả lời giống sai mật khẩu.
    valid = verify_password(
        user.password_hash if user else _dummy_hash(), body.password
    )
    if user is None or not valid:
        raise ReviewError(401, "unauthorized", "Invalid email or password")
    token = issue_token(db, user)
    db.commit()
    return LoginResult(access_token=token, account=_account(user))


@router.get("/me", operation_id="me")
def me(actor: Annotated[Principal, Depends(current_principal)], db: Db) -> Account:
    # Cùng Session với current_principal nên lấy từ identity map, không query thêm.
    return _account(db.get(User, actor.user_id))
