from uuid import uuid4


import httpx
from fastapi import FastAPI, Request

from .auth import RunContext
from .chat import complete, error
from .metering import UsageJournal


def create_app(
    *,
    tokens: dict[str, RunContext] | None = None,
    upstream: httpx.AsyncClient | None = None,
    journal: UsageJournal | None = None,
) -> FastAPI:
    application = FastAPI(title="AgentHub Model Gateway")

    @application.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.post("/v1/chat/completions")
    async def chat(request: Request):
        if tokens is None or upstream is None or journal is None:
            return error(uuid4().hex, 503, "gateway_unavailable", "Chat is not configured")
        return await complete(request, tokens, upstream, journal)

    return application


app = create_app()
