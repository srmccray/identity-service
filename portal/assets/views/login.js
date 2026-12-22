import { buildOidcResumeUrl, escapeHtml, isSafeRedirectPath } from "../security.js";
import { base64UrlToBytes, bytesToBase64Url } from "./mfa.js";

export function renderBrandingHeader(branding, headingPrefix) {
  const appName = branding?.display_name || "Identity Service";
  const logoHtml = branding?.logo_url
    ? `<img class="brand-logo" src="${escapeHtml(branding.logo_url)}" alt="${escapeHtml(appName)}" />`
    : "";
  return `
    <div class="brand-header">
      ${logoHtml}
      <div>
        <h1>${escapeHtml(headingPrefix)} ${escapeHtml(appName)}</h1>
        <p class="muted">auth.stephenmccray.com</p>
      </div>
    </div>
  `;
}

const LOGIN_ERROR_MESSAGES = {
  access_denied: "This Google account is not authorized to sign in.",
};

export function renderLoginView({
  branding = null,
  error = "",
  query = "",
  passwordAuthEnabled = true,
  passkeyAuthEnabled = passwordAuthEnabled,
} = {}) {
  const qsSuffix = query ? `?${query}` : "";
  const resolvedError = LOGIN_ERROR_MESSAGES[error] || error;
  const errorBanner = resolvedError
    ? `<div class="alert alert-error" role="alert">${escapeHtml(resolvedError)}</div>`
    : "";

  if (!passwordAuthEnabled && !passkeyAuthEnabled) {
    return `
      ${renderBrandingHeader(branding, "Sign in to")}
      ${errorBanner}
      <p class="muted" style="margin-bottom: 12px;">Sign in with your authorized Google account.</p>
      <button id="google-login-btn" type="button" class="btn btn-primary">
        Continue with Google
      </button>
    `;
  }

  return `
    ${renderBrandingHeader(branding, "Sign in to")}
    ${errorBanner}
    ${
      passwordAuthEnabled
        ? `<form id="login-form" class="stack">
      <label class="field">
        <span>Email</span>
        <input name="email" type="email" autocomplete="email" required />
      </label>
      <label class="field">
        <span>Password</span>
        <input name="password" type="password" autocomplete="current-password" required />
      </label>
      <button type="submit" class="btn btn-primary">Sign In</button>
    </form>`
        : ""
    }
    <div style="margin-top: 12px;">
      <button id="google-login-btn" type="button" class="btn ${passwordAuthEnabled ? "btn-secondary" : "btn-primary"}">
        Continue with Google
      </button>
      ${
        passkeyAuthEnabled
          ? `<button id="passkey-login-btn" type="button" class="btn btn-secondary" style="margin-top:8px;">
        Sign in with Passkey
      </button>`
          : ""
      }
    </div>
    ${
      passwordAuthEnabled
        ? `<div class="portal-links">
      <a href="/register${escapeHtml(qsSuffix)}">Create account</a>
      <a href="/forgot-password${escapeHtml(qsSuffix)}">Forgot password?</a>
    </div>`
        : ""
    }
  `;
}

export function attachLoginHandlers(root, { api, searchParams, navigate, redirect }) {
  const form = root.querySelector("#login-form");
  const googleBtn = root.querySelector("#google-login-btn");

  const completeSignIn = () => {
    const oidcResume = buildOidcResumeUrl(searchParams);
    if (oidcResume) {
      redirect(oidcResume);
      return;
    }
    const nextPath = searchParams.get("next");
    if (isSafeRedirectPath(nextPath)) {
      redirect(nextPath);
      return;
    }
    navigate("/account");
  };

  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = new FormData(form);
    try {
      const loginRes = await api.login(String(data.get("email") || ""), String(data.get("password") || ""));
      if (loginRes?.mfa_required && loginRes.mfa_challenge_token) {
        const nextQuery = new URLSearchParams(searchParams.toString());
        nextQuery.set("challenge", loginRes.mfa_challenge_token);
        navigate(`/mfa-challenge?${nextQuery.toString()}`);
        return;
      }
      completeSignIn();
    } catch (err) {
      root.dataset.lastError = err.message;
      const box = root.querySelector(".alert-error");
      if (box) box.textContent = err.message;
      else form.insertAdjacentHTML("beforebegin", `<div class="alert alert-error" role="alert">${escapeHtml(err.message)}</div>`);
    }
  });

  googleBtn?.addEventListener("click", async () => {
    const query = { redirect_uri: "/account" };
    if (searchParams.get("client_id") && searchParams.get("redirect_uri") && searchParams.get("code_challenge")) {
      query.client_id = searchParams.get("client_id");
      query.oidc_redirect_uri = searchParams.get("redirect_uri");
      query.code_challenge = searchParams.get("code_challenge");
      query.code_challenge_method = searchParams.get("code_challenge_method") || "S256";
      if (searchParams.get("scope")) query.scope = searchParams.get("scope");
      if (searchParams.get("state")) query.state = searchParams.get("state");
      if (searchParams.get("nonce")) query.nonce = searchParams.get("nonce");
    }
    const resp = await api.getGoogleLoginUrl(query);
    redirect(resp.authorization_url);
  });

  root.querySelector("#passkey-login-btn")?.addEventListener("click", async () => {
    if (typeof navigator === "undefined" || !navigator.credentials?.get) return;
    try {
      const options = await api.beginPasskeyAuth();
      const cred = await navigator.credentials.get({
        publicKey: { ...options, challenge: base64UrlToBytes(options.challenge) },
      });
      await api.finishPasskeyAuth(options.challenge, {
        id: cred.id,
        rawId: bytesToBase64Url(cred.rawId),
        type: cred.type,
        response: {
          authenticatorData: bytesToBase64Url(cred.response.authenticatorData),
          clientDataJSON: bytesToBase64Url(cred.response.clientDataJSON),
          signature: bytesToBase64Url(cred.response.signature),
        },
      }, searchParams.get("client_id"));
      completeSignIn();
    } catch (err) {
      root.dataset.lastError = err.message;
    }
  });
}
