"""Unit tests for RBAC hierarchy, Unit of Work transaction semantics, and seed catalog."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from modelmesh.cli.seed import DEFAULT_CATALOG
from modelmesh.core.exceptions import AuthorizationError
from modelmesh.db.unit_of_work import SqlAlchemyUnitOfWork
from modelmesh.modules.organizations.rbac import OrgRole, has_role, require_role


def test_rbac_role_hierarchy() -> None:
    assert has_role("owner", OrgRole.ADMIN) is True
    assert has_role("admin", OrgRole.DEVELOPER) is True
    assert has_role("developer", OrgRole.VIEWER) is True
    assert has_role("viewer", OrgRole.DEVELOPER) is False
    assert has_role("unknown", OrgRole.VIEWER) is False

    require_role("admin", OrgRole.DEVELOPER)
    require_role(None, OrgRole.OWNER, is_platform_admin=True)

    with pytest.raises(AuthorizationError):
        require_role("viewer", OrgRole.ADMIN)


async def test_unit_of_work_commits_and_rolls_back_on_error() -> None:
    mock_session = AsyncMock()

    async with SqlAlchemyUnitOfWork(lambda: mock_session) as uow:
        await uow.flush()
        await uow.commit()

    mock_session.flush.assert_awaited_once()
    mock_session.commit.assert_awaited_once()
    mock_session.rollback.assert_not_awaited()
    mock_session.close.assert_awaited_once()

    mock_session_fail = AsyncMock()
    with pytest.raises(RuntimeError, match="boom"):
        async with SqlAlchemyUnitOfWork(lambda: mock_session_fail):
            raise RuntimeError("boom")

    mock_session_fail.rollback.assert_awaited_once()
    mock_session_fail.close.assert_awaited_once()


def test_default_seed_catalog_is_consistent_and_non_negative() -> None:
    slugs = [p.slug for p in DEFAULT_CATALOG]
    assert len(slugs) == len(set(slugs))
    assert "mock" in slugs

    for provider in DEFAULT_CATALOG:
        assert provider.base_url.startswith(("http://", "https://"))
        model_keys = [m.model_key for m in provider.models]
        assert len(model_keys) == len(set(model_keys))
        for model in provider.models:
            assert model.context_window > 0
            assert model.input_cost_micro_usd_per_1k >= 0
            assert model.output_cost_micro_usd_per_1k >= 0
