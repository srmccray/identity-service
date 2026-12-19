import { createMilestone2Api } from "./api_m2.js";
import { readCsrfToken } from "./security.js";

const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export class PortalApiError extends Error {
  constructor(status, detail) {
    super(detail || `Request failed with status ${status}`);
    this.status = status;
    this.detail = detail;
  }
}

export function createPortalApi({
  fetchImpl = (...args) => globalThis.fetch(...args),
  getCookie = () => (typeof document !== "undefined" ? document.cookie : ""),
} = {}) {
  async function request(path, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = { ...(options.headers || {}) };
    if (options.body !== undefined && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    if (UNSAFE_METHODS.has(method)) {
      const csrf = readCsrfToken(getCookie());
      if (csrf) headers["X-CSRF-Token"] = csrf;
    }

    const res = await fetchImpl(path, {
      ...options,
      method,
      headers,
      credentials: "include",
    });

    if (res.status === 204) return null;
    const text = await res.text();
    let payload = null;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch {
        payload = { detail: text };
      }
    }
    if (!res.ok) {
      const detail =
        (payload && (payload.detail || payload.title)) ||
        `HTTP ${res.status}`;
      throw new PortalApiError(res.status, detail);
    }
    return payload;
  }

  return {
    getAuthConfig: () => request("/v1/auth/config"),
    getClientBranding: (clientId) =>
      request(`/v1/oidc/clients/${encodeURIComponent(clientId)}`),
    login: (email, password) =>
      request("/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      }),
    register: (email, password) =>
      request("/v1/users", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      }),
    logout: () => request("/v1/auth/logout", { method: "POST" }),
    getMe: () => request("/v1/users/me"),
    setPassword: (newPassword, currentPassword = null) =>
      request("/v1/users/me/password", {
        method: "POST",
        body: JSON.stringify({
          new_password: newPassword,
          current_password: currentPassword || null,
        }),
      }),
    requestPasswordReset: (email) =>
      request("/v1/auth/password-reset/request", {
        method: "POST",
        body: JSON.stringify({ email }),
      }),
    confirmPasswordReset: (token, newPassword) =>
      request("/v1/auth/password-reset/confirm", {
        method: "POST",
        body: JSON.stringify({ token, new_password: newPassword }),
      }),
    getSessions: () => request("/v1/users/me/sessions"),
    revokeSession: (sessionId) =>
      request(`/v1/users/me/sessions/${encodeURIComponent(sessionId)}`, {
        method: "DELETE",
      }),
    revokeOtherSessions: () =>
      request("/v1/users/me/sessions/revoke-others", { method: "POST" }),
    getGoogleLoginUrl: (query = {}) => {
      const qs = new URLSearchParams(query).toString();
      return request(`/v1/auth/google/login${qs ? `?${qs}` : ""}`);
    },
    getGoogleLinkUrl: (redirectUri = "/account") =>
      request(
        `/v1/auth/google/link?redirect_uri=${encodeURIComponent(redirectUri)}`
      ),
    unlinkIdentity: (provider) =>
      request(`/v1/users/me/identities/${encodeURIComponent(provider)}`, {
        method: "DELETE",
      }),
    deleteAccount: () => request("/v1/users/me", { method: "DELETE" }),
    ...createMilestone2Api(request),
  };
}
