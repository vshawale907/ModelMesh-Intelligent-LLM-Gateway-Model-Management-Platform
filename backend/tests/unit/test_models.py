"""Unit tests validating Phase 1 ORM metadata, relationships, and constraints."""

from __future__ import annotations

from modelmesh.db import models as orm_models
from modelmesh.db.base import Base

EXPECTED_TABLES = {
    "organizations",
    "org_memberships",
    "users",
    "api_keys",
    "providers",
    "models",
    "budgets",
    "budget_reservations",
    "benchmark_suites",
    "benchmark_runs",
    "benchmark_results",
    "gateway_requests",
    "provider_attempts",
    "routing_policies",
    "usage_ledger",
    "audit_logs",
}


def test_all_phase1_models_registered_in_metadata() -> None:
    assert set(orm_models.__all__) == {
        "ApiKey",
        "AuditLog",
        "BenchmarkResult",
        "BenchmarkRun",
        "BenchmarkSuite",
        "Budget",
        "BudgetReservation",
        "Model",
        "OrgMembership",
        "Organization",
        "Provider",
        "Request",
        "RequestAttempt",
        "RoutingPolicyRecord",
        "UsageRecord",
        "User",
    }
    assert set(Base.metadata.tables.keys()) == EXPECTED_TABLES


def test_unique_and_foreign_key_constraints_present() -> None:
    api_keys = Base.metadata.tables["api_keys"]
    assert {fk.target_fullname for fk in api_keys.foreign_keys} == {
        "organizations.id",
        "users.id",
    }

    models = Base.metadata.tables["models"]
    unique_names = {c.name for c in models.constraints if c.name}
    assert "uq_models_provider_model_key" in unique_names

    attempts = Base.metadata.tables["provider_attempts"]
    attempt_constraints = {c.name for c in attempts.constraints if c.name}
    assert "uq_provider_attempts_request_attempt_num" in attempt_constraints

    usage = Base.metadata.tables["usage_ledger"]
    usage_fk_targets = {fk.target_fullname for fk in usage.foreign_keys}
    assert "gateway_requests.id" in usage_fk_targets
    assert "organizations.id" in usage_fk_targets
    assert "api_keys.id" in usage_fk_targets
    assert "models.id" in usage_fk_targets


def test_monetary_and_budget_check_constraints_present() -> None:
    budgets = Base.metadata.tables["budgets"]
    check_names = {
        c.name for c in budgets.constraints if isinstance(c.name, str) and c.name.startswith("ck_")
    }
    assert "ck_budgets_limit_non_negative" in check_names
    assert "ck_budgets_spent_non_negative" in check_names
    assert "ck_budgets_reserved_non_negative" in check_names
    assert "ck_budgets_period_window_valid" in check_names
    assert "ck_budgets_period_valid" in check_names
