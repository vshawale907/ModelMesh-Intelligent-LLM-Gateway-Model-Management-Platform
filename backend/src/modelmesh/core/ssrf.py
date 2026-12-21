"""SSRF validation helpers for outbound LLM provider base URLs."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Iterable
from urllib.parse import urlparse

from modelmesh.core.exceptions import ValidationError

_ALWAYS_BLOCKED_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),  # Link-local / cloud metadata (e.g. 169.254.169.254)
    ipaddress.ip_network("100.64.0.0/10"),  # Carrier-grade NAT
    ipaddress.ip_network("224.0.0.0/4"),  # Multicast
    ipaddress.ip_network("240.0.0.0/4"),  # Reserved
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("fe80::/10"),  # IPv6 link-local
    ipaddress.ip_network("ff00::/8"),  # IPv6 multicast
)

_PRIVATE_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
)

_IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address


def _normalize_ip(ip: _IPAddress) -> _IPAddress:
    """Unwrap IPv6-mapped IPv4 addresses so IPv4 rules always apply."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def _is_ip_blocked(ip: _IPAddress, *, allow_private: bool) -> bool:
    normalized = _normalize_ip(ip)
    if any(normalized in net for net in _ALWAYS_BLOCKED_NETWORKS):
        return True
    return not allow_private and any(normalized in net for net in _PRIVATE_NETWORKS)


def validate_provider_base_url(
    base_url: str,
    *,
    allowed_hosts: Iterable[str] = (),
    allow_private: bool = False,
    resolve_dns: bool = False,
) -> str:
    """Validate that a provider base URL is safe against common SSRF vectors.

    Cloud metadata and link-local addresses are ALWAYS blocked, even when
    ``allow_private=True`` or a hostname appears in ``allowed_hosts``.
    """
    cleaned = base_url.strip().rstrip("/")
    parsed = urlparse(cleaned)

    if parsed.scheme not in {"http", "https"}:
        raise ValidationError(
            "Provider base URL must use http or https scheme.",
            code="invalid_provider_url",
        )
    if not parsed.hostname:
        raise ValidationError(
            "Provider base URL must include a valid hostname.",
            code="invalid_provider_url",
        )
    if parsed.username is not None or parsed.password is not None:
        raise ValidationError(
            "Provider base URL must not embed credentials.",
            code="invalid_provider_url",
        )

    hostname = parsed.hostname.lower()
    normalized_allowlist = {host.strip().lower() for host in allowed_hosts if host.strip()}
    host_is_allowlisted = hostname in normalized_allowlist

    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        if _is_ip_blocked(literal_ip, allow_private=allow_private or host_is_allowlisted):
            raise ValidationError(
                "Provider base URL resolves to a blocked IP address.",
                code="blocked_provider_url",
            )
    elif resolve_dns:
        try:
            addr_info = socket.getaddrinfo(hostname, parsed.port or 443, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise ValidationError(
                "Provider base URL hostname could not be resolved.",
                code="invalid_provider_url",
            ) from exc

        for entry in addr_info:
            resolved_ip = ipaddress.ip_address(entry[4][0])
            if _is_ip_blocked(resolved_ip, allow_private=allow_private or host_is_allowlisted):
                raise ValidationError(
                    "Provider base URL resolves to a blocked IP address.",
                    code="blocked_provider_url",
                )
    elif hostname in {"localhost", "localhost.localdomain"} and not (
        allow_private or host_is_allowlisted
    ):
        raise ValidationError(
            "Localhost provider URLs are not permitted by current SSRF policy.",
            code="blocked_provider_url",
        )

    return cleaned
