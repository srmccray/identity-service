"""Smoke test for the identity-client public package frontdoor (ADR-0003)."""

import identity_client


def test_identity_client_package_version() -> None:
    assert identity_client.__version__ == "0.2.0"
