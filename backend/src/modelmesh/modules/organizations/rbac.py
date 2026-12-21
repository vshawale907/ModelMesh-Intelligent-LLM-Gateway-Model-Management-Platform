"""Organization-scoped RBAC role hierarchy and authorization checks."""

from __future__ import annotations

from enum import StrEnum

from modelmesh.core.exceptions import AuthorizationError


class OrgRole(StrEnum):
    """Supported organization roles ordered by privilege."""

    VIEWER = "viewer"
    DEVELOPER = "developer"
    ADMIN = "admin"
    OWNER = "owner"


ROLE_RANK: dict[OrgRole, int] = {
    OrgRole.VIEWER: 1,
    OrgRole.DEVELOPER: 2,
    OrgRole.ADMIN: 3,
    OrgRole.OWNER: 4,
}


def has_role(actual_role: str | OrgRole, minimum_role: OrgRole) -> bool:
    """Return True if actual_role meets or exceeds minimum_role."""
    try:
        actual = OrgRole(actual_role)
    except ValueError:
        return False
    return ROLE_RANK[actual] >= ROLE_RANK[minimum_role]


def require_role(
    actual_role: str | None,
    minimum_role: OrgRole,
    *,
    is_platform_admin: bool = False,
) -> None:
    """Raise AuthorizationError if caller lacks the required organization role."""
    if is_platform_admin:
        return
    if actual_role is None or not has_role(actual_role, minimum_role):
        raise AuthorizationError(
            f"Requires at least '{minimum_role.value}' role in this organization.",
            code="insufficient_org_role",
        )
