"""Run a loopback Gateway for one local eval session."""

import asyncio
import os
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import uvicorn

from .auth import RunContext
from .main import create_app
from .metering import UsageJournal


async def serve() -> None:
    token = os.environ.get("AGENTHUB_EVAL_RUN_TOKEN")
    proxy_key = os.environ.get("LITELLM_MASTER_KEY")
    if not token or not proxy_key or token == proxy_key or token == "eval-local":
        raise SystemExit("Set distinct AGENTHUB_EVAL_RUN_TOKEN and LITELLM_MASTER_KEY values.")

    proxy_url = os.environ.get("LITELLM_PROXY_URL", "http://127.0.0.1:4000")
    proxy = urlsplit(proxy_url)
    if (
        proxy.scheme != "http"
        or proxy.hostname != "127.0.0.1"
        or proxy.netloc != f"127.0.0.1:{proxy.port}"
        or proxy.path not in ("", "/")
        or proxy.query
        or proxy.fragment
    ):
        raise SystemExit("LITELLM_PROXY_URL must be an HTTP origin on 127.0.0.1 with an explicit port.")

    model = os.environ.get("AGENTHUB_LOCAL_MODEL", "gemini-flash")
    context = RunContext(
        run_id=os.environ.get("AGENTHUB_LOCAL_RUN_ID") or f"local-eval-{uuid4().hex}",
        run_type="eval",
        allowed_models=frozenset({model}),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
    )
    journal_path = Path(os.environ.get("AGENTHUB_LOCAL_USAGE_DB", "reports/gateway-usage.sqlite"))
    journal_path.parent.mkdir(parents=True, exist_ok=True)
    journal = UsageJournal(journal_path)
    tokens = {sha256(token.encode()).hexdigest(): context}
    async with httpx.AsyncClient(
        base_url=proxy_url,
        headers={"Authorization": f"Bearer {proxy_key}"},
        timeout=50,
        trust_env=False,
    ) as upstream:
        application = create_app(tokens=tokens, upstream=upstream, journal=journal)
        config = uvicorn.Config(
            application, host="127.0.0.1", port=int(os.environ.get("AGENTHUB_LOCAL_PORT", "8000"))
        )
        await uvicorn.Server(config).serve()


if __name__ == "__main__":
    asyncio.run(serve())
