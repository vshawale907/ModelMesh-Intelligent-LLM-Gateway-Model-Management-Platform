"""Unit tests for idempotency deduplication store hit, tenant isolation, and TTL expiry."""

from __future__ import annotations

from modelmesh.modules.gateway.idempotency import InMemoryIdempotencyStore


async def test_idempotency_store_hit_miss_isolation_and_expiry() -> None:
    now = 100.0
    store = InMemoryIdempotencyStore(clock=lambda: now)

    assert await store.get(organization_id="org-1", key="idem-1") is None

    await store.set(
        organization_id="org-1",
        key="idem-1",
        payload={"id": "req_1", "content": "cached"},
        ttl_seconds=60,
    )
    assert await store.get(organization_id="org-1", key="idem-1") == {
        "id": "req_1",
        "content": "cached",
    }
    # Strictly tenant-isolated
    assert await store.get(organization_id="org-2", key="idem-1") is None

    # Expires after TTL
    now = 161.0
    assert await store.get(organization_id="org-1", key="idem-1") is None
