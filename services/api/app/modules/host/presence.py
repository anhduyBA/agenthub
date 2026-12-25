"""Presence trong Redis, tự hết hạn sau MISSED_HEARTBEATS nhịp kể cả khi API chết.

Presence chỉ để hiển thị online/offline. Giao việc dựa vào kết nối thật trong relay,
nên Redis hỏng thì catalog báo offline chứ không làm sai trạng thái run hay tiền.
"""

import logging
import os
from collections.abc import Iterable
from functools import lru_cache
from uuid import UUID

from redis import Redis
from redis.exceptions import RedisError

from ...settings import PRESENCE_TTL_SECONDS

logger = logging.getLogger("agenthub.presence")
HOST = "agenthub:presence:host:"
AGENT = "agenthub:presence:agent:"

# Chỉ xoá khoá còn thuộc phiên này: phiên mới của cùng máy có thể đã ghi đè.
_DELETE_IF_OWNED = """
for _, key in ipairs(KEYS) do
  if redis.call('GET', key) == ARGV[1] then redis.call('DEL', key) end
end
"""


@lru_cache
def _redis() -> Redis:
    return Redis.from_url(
        os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"),
        socket_timeout=1,
        socket_connect_timeout=1,
        decode_responses=True,
    )


def _keys(host_id: UUID, digests: Iterable[str]) -> list[str]:
    return [f"{HOST}{host_id}", *(AGENT + digest for digest in digests)]


def beat(host_id: UUID, session_id: UUID, digests: Iterable[str]) -> None:
    try:
        with _redis().pipeline() as pipe:
            for key in _keys(host_id, digests):
                pipe.set(key, str(session_id), ex=PRESENCE_TTL_SECONDS)
            pipe.execute()
    except RedisError:
        logger.warning("Presence write failed host_id=%s", host_id)


def clear(host_id: UUID, session_id: UUID, digests: Iterable[str]) -> None:
    keys = _keys(host_id, digests)
    try:
        _redis().eval(_DELETE_IF_OWNED, len(keys), *keys, str(session_id))
    except RedisError:
        logger.warning("Presence clear failed host_id=%s", host_id)


def _present(prefix: str, names: list[str]) -> set[str]:
    if not names:
        return set()
    try:
        values = _redis().mget([prefix + name for name in names])
    except RedisError:
        logger.warning("Presence read failed")
        return set()
    return {name for name, value in zip(names, values, strict=True) if value}


def online_hosts(host_ids: Iterable[UUID]) -> set[UUID]:
    return {UUID(name) for name in _present(HOST, [str(i) for i in host_ids])}


def online_digests(digests: Iterable[str]) -> set[str]:
    return _present(AGENT, list(digests))
