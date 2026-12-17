"""Check the three local Compose services from a Python client."""

import os
from pathlib import Path
from uuid import uuid4

import psycopg
from dotenv import dotenv_values
from minio import Minio
from redis import Redis

LOCAL_ENV = dotenv_values(Path(__file__).resolve().parents[1] / ".env")


def setting(name: str, default: str) -> str:
    return os.getenv(name, LOCAL_ENV.get(name)) or default


def test_postgres_vector_distance():
    with psycopg.connect(
        host=setting("POSTGRES_HOST", "127.0.0.1"),
        port=int(setting("POSTGRES_PORT", "5432")),
        user=setting("POSTGRES_USER", "agenthub"),
        password=setting("POSTGRES_PASSWORD", "change-me"),
        dbname=setting("POSTGRES_DB", "agenthub"),
        connect_timeout=5,
    ) as db:
        result = db.execute("SELECT '[0,0]'::vector <-> '[3,4]'::vector")
        assert result.fetchone() == (5.0,)


def test_redis_round_trip():
    port = setting("REDIS_PORT", "6379")
    with Redis.from_url(
        setting("REDIS_URL", f"redis://127.0.0.1:{port}/0"), socket_timeout=5
    ) as cache:
        key = f"agenthub:smoke:{uuid4()}"
        cache.set(key, b"hello", ex=30)
        assert cache.getdel(key) == b"hello"


def test_minio_authenticated_access():
    port = setting("MINIO_API_PORT", "9000")
    storage = Minio(
        setting("MINIO_ENDPOINT", f"127.0.0.1:{port}"),
        access_key=setting("MINIO_ROOT_USER", "agenthub"),
        secret_key=setting("MINIO_ROOT_PASSWORD", "change-me-too"),
        secure=False,
    )
    assert isinstance(storage.list_buckets(), list)
