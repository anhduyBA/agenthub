from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from typing import Literal


@dataclass(frozen=True)
class RunContext:
    run_id: str
    run_type: Literal["rental", "eval"]
    allowed_models: frozenset[str]
    expires_at: datetime
    rental_id: str | None = None


def resolve_token(authorization: str, tokens: dict[str, RunContext]) -> RunContext | None:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token or any(c.isspace() for c in token):
        return None
    context = tokens.get(sha256(token.encode()).hexdigest())
    if context is None or context.expires_at <= datetime.now(timezone.utc):
        return None
    return context
