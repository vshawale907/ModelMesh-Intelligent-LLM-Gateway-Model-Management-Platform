"""Unit tests for RedisKeyBuilder and RedisManager lifecycle."""

from __future__ import annotations

import pytest

from modelmesh.core.config import Settings
from modelmesh.redis.client import RedisKeyBuilder, RedisManager


def test_redis_key_builder_namespaces_segments() -> None:
    builder = RedisKeyBuilder("modelmesh")
    assert builder.build("ratelimit", "rpm", "org_1") == "modelmesh:ratelimit:rpm:org_1"
    assert builder.build(":health:", "ping:") == "modelmesh:health:ping"


def test_redis_key_builder_rejects_empty_prefix_or_segments() -> None:
    with pytest.raises(ValueError, match="prefix"):
        RedisKeyBuilder(":::")
    builder = RedisKeyBuilder("modelmesh")
    with pytest.raises(ValueError, match="segment"):
        builder.build("", ":")


async def test_redis_manager_uninitialized_client_raises(test_settings: Settings) -> None:
    manager = RedisManager(test_settings)
    with pytest.raises(RuntimeError, match="not initialized"):
        _ = manager.client
    assert await manager.check_health(timeout_seconds=0.5) is False
