"""Opt-in single-worker demo. Never mount this entry point on staging."""

import os
import secrets
from pathlib import Path
from uuid import uuid4

from fastapi import Header

from agenthub_review import load_manifest
from app.main import app
from app.modules.review.routes import Principal, current_principal, get_store
from app.modules.review.store import MemoryStore, ReviewError, Version

token = os.environ["AGENTHUB_DEMO_ADMIN_TOKEN"]
if not token or not token.isascii() or not token.strip():
    raise ValueError("Set a nonempty ASCII demo token")
actor = Principal(uuid4(), "admin")
manifest, digest = load_manifest(
    Path(__file__).resolve().parents[2] / "docs/manifest.example.yaml"
)
app.state.review_store = MemoryStore(
    [Version(uuid4(), uuid4(), "Duy", digest, manifest)]
)


def demo_account(authorization: str = Header(default="")):
    if not secrets.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise ReviewError(401, "unauthorized", "Invalid demo session")
    return actor


app.dependency_overrides[current_principal] = demo_account
app.dependency_overrides[get_store] = lambda: app.state.review_store
