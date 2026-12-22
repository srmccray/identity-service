import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  buildOidcResumeUrl,
  escapeHtml,
  isSafeRedirectPath,
  readCsrfToken,
  sanitizeHexColor,
} from "../assets/security.js";
import { createPortalApi } from "../assets/api.js";
import { renderLoginView } from "../assets/views/login.js";
import { renderRegisterView } from "../assets/views/register.js";
import { renderAccountView } from "../assets/views/account.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const portalRoot = path.resolve(__dirname, "..");

test("portal source contains zero localStorage or sessionStorage token persistence", () => {
  const assetFiles = [
    "assets/security.js",
    "assets/api.js",
    "assets/app.js",
    "assets/views/login.js",
    "assets/views/register.js",
    "assets/views/reset.js",
    "assets/views/account.js",
  ];
  for (const rel of assetFiles) {
    const content = fs.readFileSync(path.join(portalRoot, rel), "utf8");
    assert.equal(content.includes("localStorage"), false, `${rel} must not use localStorage`);
    assert.equal(content.includes("sessionStorage"), false, `${rel} must not use sessionStorage`);
  }
});

test("security helpers guard against XSS, unsafe redirects, and parse CSRF cookie", () => {
  assert.equal(
    readCsrfToken("foo=1; csrf_token=tok%2Dabc; bar=2"),
    "tok-abc"
  );
  assert.equal(isSafeRedirectPath("/account?linked=success"), true);
  assert.equal(isSafeRedirectPath("//evil.example/steal"), false);
  assert.equal(isSafeRedirectPath("https://evil.example/steal"), false);
  assert.equal(isSafeRedirectPath("javascript:alert(1)"), false);
  assert.equal(sanitizeHexColor("#a855f7"), "#a855f7");
  assert.equal(sanitizeHexColor("red;background:url(x)"), "#a855f7");
  assert.equal(
    escapeHtml('<script>alert("xss")</script>'),
    "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;"
  );
});

test("buildOidcResumeUrl preserves OIDC PKCE params cleanly", () => {
  const url = buildOidcResumeUrl(
    "?client_id=movie-ranking-web&redirect_uri=https%3A%2F%2Fmovies.example.test%2Fcb&code_challenge=abc123&state=s1"
  );
  assert.ok(url.startsWith("/oauth/authorize?"));
  assert.ok(url.includes("client_id=movie-ranking-web"));
  assert.ok(url.includes("code_challenge_method=S256"));
  assert.equal(buildOidcResumeUrl("?foo=bar"), null);
});

test("createPortalApi attaches credentials and X-CSRF-Token on unsafe methods only", async () => {
  const calls = [];
  const api = createPortalApi({
    getCookie: () => "csrf_token=csrf-xyz",
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      return new Response(JSON.stringify({ revoked_count: 1 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    },
  });

  await api.getMe();
  await api.revokeOtherSessions();

  assert.equal(calls[0].init.credentials, "include");
  assert.equal(calls[0].init.headers["X-CSRF-Token"], undefined);
  assert.equal(calls[1].init.credentials, "include");
  assert.equal(calls[1].init.headers["X-CSRF-Token"], "csrf-xyz");
});

test("views render client branding safely and account actions without XSS", () => {
  const loginHtml = renderLoginView({
    branding: { display_name: "Movie Ranking", logo_url: "https://movies.example.test/logo.svg" },
    error: "<img onerror=alert(1)>",
  });
  assert.ok(loginHtml.includes("Sign in to Movie Ranking"));
  assert.ok(!loginHtml.includes("<img onerror"));

  const regHtml = renderRegisterView({ branding: { display_name: "Movie Ranking" } });
  assert.ok(regHtml.includes("Create account for Movie Ranking"));

  const acctHtml = renderAccountView({
    profile: {
      email: "elena@example.com",
      has_password: false,
      linked_identities: [{ provider: "google" }],
    },
    sessions: [{ id: "fam-1", client_id: "movie-ranking-web", kind: "refresh_family" }],
  });
  assert.ok(acctHtml.includes("Set Password"));
  assert.ok(acctHtml.includes("Google (Linked)"));
  assert.ok(acctHtml.includes("movie-ranking-web"));
});

test("google-only portal mode hides password forms and maps access_denied errors", () => {
  const googleOnlyLogin = renderLoginView({
    passwordAuthEnabled: false,
    error: "access_denied",
  });
  assert.equal(googleOnlyLogin.includes('id="login-form"'), false);
  assert.equal(googleOnlyLogin.includes("/register"), false);
  assert.ok(googleOnlyLogin.includes('id="google-login-btn"'));
  assert.ok(googleOnlyLogin.includes("This Google account is not authorized to sign in."));

  const googleOnlyAcct = renderAccountView({
    profile: {
      email: "owner@example.com",
      has_password: false,
      linked_identities: [{ provider: "google" }],
    },
    sessions: [],
    passwordAuthEnabled: false,
  });
  assert.equal(googleOnlyAcct.includes('id="password-form"'), false);
  assert.ok(googleOnlyAcct.includes("Google (Linked)"));

  const clientGoogleOnly = renderLoginView({
    branding: { display_name: "Movie Ranking", allowed_auth_methods: ["google"] },
    passwordAuthEnabled: false,
    passkeyAuthEnabled: false,
  });
  assert.ok(clientGoogleOnly.includes("Continue with Google"));
  assert.equal(clientGoogleOnly.includes('id="login-form"'), false);
  assert.equal(clientGoogleOnly.includes('id="passkey-login-btn"'), false);
});
