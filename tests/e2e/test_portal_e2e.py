"""Headless Chromium Playwright E2E tests across Portal, OIDC PKCE, Workspaces, MFA, and /admin."""

from __future__ import annotations

import base64
import hashlib
import re
import time
from typing import Any
from urllib.parse import urlencode

import httpx

from authn.totp import compute_totp_code


def _pkce_pair(verifier: str) -> tuple[str, str]:
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    return verifier, challenge


def test_e2e_register_login_oidc_pkce_and_session_revoke(
    e2e_server: dict[str, Any], browser_instance: Any
) -> None:
    base_url = e2e_server["base_url"]
    admin_key = e2e_server["admin_key"]
    cb_url = e2e_server["callback_url"]

    httpx.post(
        f"{base_url}/v1/admin/clients",
        headers={"X-Admin-Key": admin_key},
        json={
            "client_id": "e2e-movies",
            "display_name": "E2E Movies",
            "redirect_uris": [cb_url],
        },
        timeout=5.0,
    ).raise_for_status()

    ctx = browser_instance.new_context()
    page = ctx.new_page()
    try:
        # 1. Register -> lands on /account -> sign out -> log back in
        page.goto(f"{base_url}/register")
        page.fill('#register-form input[name="email"]', "elena-e2e@example.com")
        page.fill('#register-form input[name="password"]', "StrongPass!123")
        page.click('#register-form button[type="submit"]')
        page.wait_for_selector("#logout-btn")
        assert "elena-e2e@example.com" in page.content()

        page.click("#logout-btn")
        page.wait_for_selector("#login-form")

        # 2. Full OIDC S256 PKCE browser redirect loop
        verifier, challenge = _pkce_pair("e2e-pkce-verifier-" + "a" * 32)
        auth_qs = urlencode(
            {
                "response_type": "code",
                "client_id": "e2e-movies",
                "redirect_uri": cb_url,
                "scope": "openid profile email offline_access",
                "state": "st-e2e-1",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
        page.goto(f"{base_url}/oauth/authorize?{auth_qs}")
        page.wait_for_selector("#login-form")
        assert "E2E Movies" in page.content()

        page.fill('#login-form input[name="email"]', "elena-e2e@example.com")
        page.fill('#login-form input[name="password"]', "StrongPass!123")
        page.click('#login-form button[type="submit"]')
        page.wait_for_selector("#cb-code")

        code = page.text_content("#cb-code") or ""
        state = page.text_content("#cb-state") or ""
        assert code
        assert state == "st-e2e-1"

        token_resp = httpx.post(
            f"{base_url}/oauth/token",
            data={
                "grant_type": "authorization_code",
                "client_id": "e2e-movies",
                "code": code,
                "redirect_uri": cb_url,
                "code_verifier": verifier,
            },
            timeout=5.0,
        )
        assert token_resp.status_code == 200
        assert "access_token" in token_resp.json()
        assert "id_token" in token_resp.json()

        # 3. Revoke active session from /account
        page.goto(f"{base_url}/account")
        page.wait_for_selector(".revoke-session-btn")
        before_count = page.locator(".revoke-session-btn").count()
        page.locator(".revoke-session-btn").first.click()
        page.wait_for_timeout(400)
        after_count = page.locator(".revoke-session-btn").count()
        assert after_count < before_count
    finally:
        ctx.close()


def test_e2e_workspaces_invite_and_totp_mfa_step_up(
    e2e_server: dict[str, Any], browser_instance: Any
) -> None:
    base_url = e2e_server["base_url"]
    owner_ctx = browser_instance.new_context()
    guest_ctx = browser_instance.new_context()
    owner_page = owner_ctx.new_page()
    guest_page = guest_ctx.new_page()
    try:
        # Owner registers and creates workspace + invite
        owner_page.goto(f"{base_url}/register")
        owner_page.fill('#register-form input[name="email"]', "marcus-e2e@example.com")
        owner_page.fill('#register-form input[name="password"]', "StrongPass!123")
        owner_page.click('#register-form button[type="submit"]')
        owner_page.wait_for_selector("#logout-btn")

        owner_page.goto(f"{base_url}/workspaces")
        owner_page.wait_for_selector("#create-workspace-form")
        owner_page.fill('#create-workspace-form input[name="name"]', "E2E Film Club")
        owner_page.fill('#create-workspace-form input[name="slug"]', "e2e-film-club")
        owner_page.click('#create-workspace-form button[type="submit"]')
        owner_page.wait_for_selector("#invite-member-form")

        owner_page.fill('#invite-member-form input[name="email"]', "guest-e2e@example.com")
        owner_page.click('#invite-member-form button[type="submit"]')
        owner_page.wait_for_function("document.body.innerText.includes('Share link:')")
        body_text = owner_page.text_content("body") or ""
        match = re.search(r"invite=([A-Za-z0-9_-]+)", body_text)
        assert match, f"Expected invite link in workspace page, got: {body_text}"
        invite_token = match.group(1)

        # Guest registers and accepts invite via /workspaces?invite=...
        guest_page.goto(f"{base_url}/register")
        guest_page.fill('#register-form input[name="email"]', "guest-e2e@example.com")
        guest_page.fill('#register-form input[name="password"]', "StrongPass!123")
        guest_page.click('#register-form button[type="submit"]')
        guest_page.wait_for_selector("#logout-btn")

        guest_page.goto(f"{base_url}/workspaces?invite={invite_token}")
        guest_page.wait_for_selector("#accept-invite-btn")
        guest_page.click("#accept-invite-btn")
        guest_page.wait_for_timeout(400)
        assert "E2E Film Club" in guest_page.content()

        # Owner enrolls TOTP MFA -> logs out -> passes /mfa-challenge step-up
        owner_page.goto(f"{base_url}/account")
        owner_page.wait_for_selector("#enroll-totp-btn")
        owner_page.click("#enroll-totp-btn")
        owner_page.wait_for_selector("#totp-confirm-form")
        secret = (owner_page.text_content("code") or "").strip()
        assert secret
        step = int(time.time() // 30)
        owner_page.fill('#totp-confirm-form input[name="code"]', compute_totp_code(secret, step))
        owner_page.click('#totp-confirm-form button[type="submit"]')
        owner_page.wait_for_selector("#disable-totp-btn")

        owner_page.click("#logout-btn")
        owner_page.wait_for_selector("#login-form")
        owner_page.fill('#login-form input[name="email"]', "marcus-e2e@example.com")
        owner_page.fill('#login-form input[name="password"]', "StrongPass!123")
        owner_page.click('#login-form button[type="submit"]')
        owner_page.wait_for_selector("#mfa-challenge-form")
        owner_page.fill('#mfa-challenge-form input[name="code"]', compute_totp_code(secret, step + 1))
        owner_page.click('#mfa-challenge-form button[type="submit"]')
        owner_page.wait_for_selector("#logout-btn")
    finally:
        owner_ctx.close()
        guest_ctx.close()


def test_e2e_admin_console_session_storage_and_chain_verify(
    e2e_server: dict[str, Any], browser_instance: Any
) -> None:
    base_url = e2e_server["base_url"]
    admin_key = e2e_server["admin_key"]
    ctx = browser_instance.new_context()
    page = ctx.new_page()
    try:
        page.goto(f"{base_url}/admin")
        page.wait_for_selector("#admin-unlock-form")
        page.fill("#admin-key-input", admin_key)
        page.click('#admin-unlock-form button[type="submit"]')
        page.wait_for_selector("#verify-chain-btn")

        # Stored strictly in sessionStorage, never localStorage
        ss_val = page.evaluate("window.sessionStorage.getItem('identity_admin_key')")
        ls_len = page.evaluate("window.localStorage.length")
        assert ss_val == admin_key
        assert ls_len == 0

        # Verify hash chain works end-to-end
        page.click("#verify-chain-btn")
        page.wait_for_selector("#audit-verify-result")
        assert "Chain valid" in (page.text_content("#audit-verify-result") or "")

        # Lock clears sessionStorage
        page.click("#admin-lock-btn")
        page.wait_for_selector("#admin-unlock-form")
        ss_after = page.evaluate("window.sessionStorage.getItem('identity_admin_key')")
        assert ss_after is None
    finally:
        ctx.close()
