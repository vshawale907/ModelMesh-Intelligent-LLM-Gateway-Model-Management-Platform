"""Integration tests against real PostgreSQL and Redis services."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select

from modelmesh.core.config import get_settings
from modelmesh.db.session import DatabaseManager
from modelmesh.modules.api_keys.models import ApiKey
from modelmesh.modules.audit.models import Request, RequestAttempt
from modelmesh.modules.auth.models import User
from modelmesh.modules.budgets.models import Budget
from modelmesh.modules.catalog.models import Model, Provider
from modelmesh.modules.organizations.models import Organization
from modelmesh.modules.usage.models import UsageRecord
from modelmesh.redis.client import RedisManager

pytestmark = pytest.mark.integration


async def test_live_postgres_redis_health_and_model_roundtrip() -> None:
    settings = get_settings()
    db_manager = DatabaseManager(settings)
    redis_manager = RedisManager(settings)
    await redis_manager.connect()

    try:
        db_ok = await db_manager.check_health(timeout_seconds=3.0)
        redis_ok = await redis_manager.check_health(timeout_seconds=3.0)
        if not (db_ok and redis_ok):
            pytest.skip("Live PostgreSQL and/or Redis not reachable in this environment.")

        # Verify Redis round-trip under namespaced key
        test_key = redis_manager.keys.build("test", uuid.uuid4().hex)
        await redis_manager.client.set(test_key, "ok", ex=30)
        assert await redis_manager.client.get(test_key) == "ok"
        await redis_manager.client.delete(test_key)

        suffix = uuid.uuid4().hex[:8]
        now = datetime.now(tz=UTC)
        async with db_manager.session_factory() as session:
            org = Organization(name=f"Org {suffix}", slug=f"org-{suffix}")
            user = User(
                email=f"user-{suffix}@example.com",
                full_name="Test User",
                password_hash="argon2id-placeholder-hash",
            )
            provider = Provider(
                slug=f"mock-{suffix}",
                display_name="Mock Provider",
                base_url="http://localhost:9000",
                is_local=True,
                config_json={},
            )
            session.add_all([org, user, provider])
            await session.flush()

            model = Model(
                provider_id=provider.id,
                model_key="mock-gpt",
                display_name="Mock GPT",
                context_window=8192,
                input_cost_micro_usd_per_1k=100,
                output_cost_micro_usd_per_1k=200,
                capabilities={"chat": True},
            )
            api_key = ApiKey(
                organization_id=org.id,
                created_by_user_id=user.id,
                name="Dev Key",
                key_prefix=f"mm_test_{suffix}",
                key_hash="0" * 64,
                scopes=["chat:completions"],
            )
            budget = Budget(
                organization_id=org.id,
                period="monthly",
                limit_micro_usd=1_000_000,
                period_start=now,
                period_end=now + timedelta(days=30),
            )
            session.add_all([model, api_key, budget])
            await session.flush()

            gw_req = Request(
                request_id=f"req_{suffix}",
                organization_id=org.id,
                user_id=user.id,
                api_key_id=api_key.id,
                requested_model="mock-gpt",
                final_provider=provider.slug,
                final_model=model.model_key,
                status="succeeded",
                http_status=200,
                attempt_count=1,
                latency_ms=42,
                prompt_tokens=10,
                completion_tokens=20,
                cost_micro_usd=5,
                metadata_redacted={},
            )
            session.add(gw_req)
            await session.flush()

            attempt = RequestAttempt(
                gateway_request_id=gw_req.id,
                model_id=model.id,
                attempt_number=1,
                provider_slug=provider.slug,
                model_key=model.model_key,
                outcome="success",
                http_status=200,
                latency_ms=40,
            )
            usage = UsageRecord(
                gateway_request_id=gw_req.id,
                organization_id=org.id,
                user_id=user.id,
                api_key_id=api_key.id,
                model_id=model.id,
                prompt_tokens=10,
                completion_tokens=20,
                total_tokens=30,
                cost_micro_usd=5,
            )
            session.add_all([attempt, usage])
            await session.commit()

            fetched = await session.scalar(
                select(Request).where(Request.request_id == f"req_{suffix}")
            )
            assert fetched is not None
            assert fetched.cost_micro_usd == 5

            # Clean up committed test rows cleanly in FK order.
            await session.execute(delete(UsageRecord).where(UsageRecord.id == usage.id))
            await session.execute(delete(RequestAttempt).where(RequestAttempt.id == attempt.id))
            await session.execute(delete(Request).where(Request.id == gw_req.id))
            await session.execute(delete(Budget).where(Budget.id == budget.id))
            await session.execute(delete(ApiKey).where(ApiKey.id == api_key.id))
            await session.execute(delete(Model).where(Model.id == model.id))
            await session.execute(delete(Provider).where(Provider.id == provider.id))
            await session.execute(delete(User).where(User.id == user.id))
            await session.execute(delete(Organization).where(Organization.id == org.id))
            await session.commit()
    finally:
        await redis_manager.close()
        await db_manager.dispose()
