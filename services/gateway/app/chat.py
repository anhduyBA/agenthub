import asyncio
import sqlite3
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .auth import RunContext, resolve_token
from .metering import UsageJournal


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    role: Literal["system", "user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    model: str = Field(min_length=1)
    messages: list[Message] = Field(min_length=1)
    temperature: float | None = Field(default=None, ge=0, le=2, allow_inf_nan=False)
    max_tokens: int = Field(default=1024, gt=0)
    stream: bool = False


class Usage(BaseModel):
    model_config = ConfigDict(strict=True)

    prompt_tokens: int = Field(ge=0, le=2**63 - 1)
    completion_tokens: int = Field(ge=0, le=2**63 - 1)


def error(request_id: str, status: int, code: str, message: str) -> JSONResponse:
    headers = {"X-Request-ID": request_id}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse(
        status_code=status,
        content={"error": {"message": message, "type": "gateway_error", "param": None, "code": code}},
        headers=headers,
    )


async def complete(
    request: Request,
    tokens: dict[str, RunContext],
    upstream: httpx.AsyncClient,
    journal: UsageJournal,
) -> JSONResponse:
    request_id = uuid4().hex
    context = resolve_token(request.headers.get("authorization", ""), tokens)
    if context is None:
        return error(request_id, 401, "invalid_token", "Missing or invalid run token")
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        return error(request_id, 400, "invalid_request", "Expected a JSON request")
    try:
        body = ChatRequest.model_validate_json(await request.body())
    except ValidationError:
        return error(request_id, 400, "invalid_request", "Invalid chat request")
    if body.stream:
        return error(request_id, 400, "stream_not_supported", "Streaming is unavailable")
    if body.model not in context.allowed_models:
        return error(request_id, 403, "model_not_allowed", "Model unavailable for this run")

    try:
        await asyncio.to_thread(journal.start, request_id, context, body.model)
    except sqlite3.Error:
        return error(request_id, 503, "usage_unavailable", "Usage journal unavailable")

    try:
        async with asyncio.timeout(50):
            response = await upstream.post(
                "/v1/chat/completions",
                json=body.model_dump(exclude_none=True),
            )
    except (TimeoutError, httpx.TimeoutException):
        return error(request_id, 504, "upstream_timeout", "Model request timed out")
    except httpx.RequestError:
        return error(request_id, 502, "upstream_error", "Model request failed")
    if response.status_code == 429:
        return error(request_id, 429, "upstream_rate_limited", "Model rate limit reached")
    if response.status_code != 200:
        return error(request_id, 502, "upstream_error", "Model request failed")

    try:
        data = response.json()
        usage = Usage.model_validate(data["usage"])
    except (ValueError, KeyError, TypeError):
        return error(request_id, 502, "upstream_usage_missing", "Model usage unavailable")

    try:
        await asyncio.to_thread(journal.record, request_id, usage.prompt_tokens, usage.completion_tokens)
    except sqlite3.Error:
        return error(request_id, 503, "usage_unavailable", "Usage could not be recorded")

    try:
        if not isinstance(data["choices"][0]["message"]["content"], str):
            raise ValueError("Expected text")
    except (KeyError, IndexError, TypeError, ValueError):
        return error(request_id, 502, "upstream_error", "Invalid model response")
    data["usage"] = {
        **usage.model_dump(),
        "total_tokens": usage.prompt_tokens + usage.completion_tokens,
    }
    data["model"] = body.model
    return JSONResponse(content=data, headers={"X-Request-ID": request_id})
