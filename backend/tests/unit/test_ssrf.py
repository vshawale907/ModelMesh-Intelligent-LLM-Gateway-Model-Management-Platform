"""Unit tests for SSRF protection on outbound provider base URLs."""

from __future__ import annotations

import pytest

from modelmesh.core.exceptions import ValidationError
from modelmesh.core.ssrf import validate_provider_base_url


def test_allows_public_https_provider_urls() -> None:
    assert validate_provider_base_url("https://api.openai.com/v1/") == "https://api.openai.com/v1"
    assert (
        validate_provider_base_url("https://generativelanguage.googleapis.com/v1beta")
        == "https://generativelanguage.googleapis.com/v1beta"
    )


def test_blocks_non_http_schemes_and_embedded_credentials() -> None:
    with pytest.raises(ValidationError, match="http or https"):
        validate_provider_base_url("file:///etc/passwd")
    with pytest.raises(ValidationError, match="credentials"):
        validate_provider_base_url("https://user:pass@api.openai.com/v1")


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data",
        "http://[::ffff:169.254.169.254]/latest/meta-data",
        "http://100.64.0.1/api",
        "http://0.0.0.0:8000",
        "http://[fe80::1]/api",
    ],
)
def test_always_blocks_metadata_and_link_local_even_when_allow_private(url: str) -> None:
    with pytest.raises(ValidationError, match="blocked IP"):
        validate_provider_base_url(url, allow_private=True, allowed_hosts=["169.254.169.254"])


def test_private_and_localhost_require_explicit_opt_in() -> None:
    with pytest.raises(ValidationError, match="blocked IP"):
        validate_provider_base_url("http://127.0.0.1:11434")
    with pytest.raises(ValidationError, match="Localhost"):
        validate_provider_base_url("http://localhost:11434")

    assert (
        validate_provider_base_url("http://127.0.0.1:11434", allow_private=True)
        == "http://127.0.0.1:11434"
    )
    assert (
        validate_provider_base_url("http://localhost:11434", allowed_hosts=["localhost"])
        == "http://localhost:11434"
    )
