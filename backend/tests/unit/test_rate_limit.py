"""Unit and concurrency tests for atomic multi-scope token bucket rate limiting."""

from __future__ import annotations

import asyncio

import pytest

from modelmesh.core.exceptions import RateLimitExceededError
from modelmesh.modules.rate_limit.limiter import (
    InMemoryTokenBucketBackend,
    RateLimiterService,
)


async def test_rpm_exhaustion_refill_and_headers() -> None:
    now = 0.0
    backend = InMemoryTokenBucketBackend(clock=lambda: now)
    limiter = RateLimiterService(backend)

    r1 = await limiter.check_and_consume(organization_id="org1", org_rpm=2)
    r2 = await limiter.check_and_consume(organization_id="org1", org_rpm=2)
    rpm_key = limiter.build_key("organization", "org1", "rpm")
    assert r1.to_headers(rpm_key=rpm_key)["X-RateLimit-Remaining-RPM"] == "1"
    assert r2.to_headers(rpm_key=rpm_key)["X-RateLimit-Remaining-RPM"] == "0"

    with pytest.raises(RateLimitExceededError) as exc_info:
        await limiter.check_and_consume(organization_id="org1", org_rpm=2)
    assert exc_info.value.retry_after_seconds is not None
    assert exc_info.value.details["scope"] == "organization"
    assert exc_info.value.details["metric"] == "rpm"

    # After 30s (half window of 60s), 1 token has refilled (capacity=2)
    now = 30.0
    r3 = await limiter.check_and_consume(organization_id="org1", org_rpm=2)
    assert r3.allowed is True


async def test_multi_scope_atomic_no_quota_leak_and_tpm_reconcile() -> None:
    backend = InMemoryTokenBucketBackend(clock=lambda: 0.0)
    limiter = RateLimiterService(backend)

    # Consume the sole API-key token
    await limiter.check_and_consume(
        organization_id="org1",
        user_id="user1",
        api_key_id="key1",
        org_rpm=10,
        user_rpm=10,
        api_key_rpm=1,
        org_tpm=1000,
        estimated_tokens=400,
    )

    # Second call fails on api_key RPM -> MUST NOT consume org/user RPM or org TPM!
    with pytest.raises(RateLimitExceededError) as exc_info:
        await limiter.check_and_consume(
            organization_id="org1",
            user_id="user1",
            api_key_id="key1",
            org_rpm=10,
            user_rpm=10,
            api_key_rpm=1,
            org_tpm=1000,
            estimated_tokens=400,
        )
    assert exc_info.value.details["scope"] == "api_key"

    # A different key in the same org still sees 9 org RPM and 600 org TPM left
    res = await limiter.check_and_consume(
        organization_id="org1",
        api_key_id="key2",
        org_rpm=10,
        org_tpm=1000,
        api_key_rpm=5,
        estimated_tokens=500,
    )
    assert res.remaining_by_key is not None
    assert res.remaining_by_key[limiter.build_key("organization", "org1", "rpm")] == 8
    assert res.remaining_by_key[limiter.build_key("organization", "org1", "tpm")] == 100

    # Reconcile over-estimated tokens (refund 250 tokens -> 350 remaining)
    await limiter.reconcile_tokens(
        scope="organization",
        entity_id="org1",
        capacity=1000,
        estimated_tokens=500,
        actual_tokens=250,
    )
    after = await limiter.check_and_consume(
        organization_id="org1",
        org_tpm=1000,
        estimated_tokens=300,
    )
    assert after.remaining_by_key is not None
    assert after.remaining_by_key[limiter.build_key("organization", "org1", "tpm")] == 50


async def test_concurrent_rate_limit_storm_never_exceeds_capacity() -> None:
    backend = InMemoryTokenBucketBackend(clock=lambda: 100.0)
    limiter = RateLimiterService(backend)

    async def _attempt() -> bool:
        try:
            await limiter.check_and_consume(organization_id="org_storm", org_rpm=10)
            return True
        except RateLimitExceededError:
            return False

    results = await asyncio.gather(*(_attempt() for _ in range(50)))
    assert sum(results) == 10
    assert results.count(False) == 40
