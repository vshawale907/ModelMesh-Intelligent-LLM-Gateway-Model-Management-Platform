"""Central import registry for ORM models so Alembic discovers all tables."""

from modelmesh.modules.api_keys.models import ApiKey
from modelmesh.modules.audit.models import AuditLog, Request, RequestAttempt
from modelmesh.modules.auth.models import User
from modelmesh.modules.benchmarks.models import BenchmarkResult, BenchmarkRun, BenchmarkSuite
from modelmesh.modules.budgets.models import Budget, BudgetReservation
from modelmesh.modules.catalog.models import Model, Provider
from modelmesh.modules.organizations.models import Organization, OrgMembership
from modelmesh.modules.routing.models import RoutingPolicyRecord
from modelmesh.modules.usage.models import UsageRecord

__all__ = [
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
]
