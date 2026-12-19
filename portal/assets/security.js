/**
 * Security helpers for the Hosted Auth & Account Portal.
 * Tokens remain strictly in httpOnly cookies; nothing secret is stored in Web Storage.
 */

const HTML_ESCAPE_MAP = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

export function escapeHtml(raw) {
  return String(raw ?? "").replace(/[&<>"']/g, (ch) => HTML_ESCAPE_MAP[ch]);
}

export function readCsrfToken(cookieHeader = "") {
  const source =
    cookieHeader || (typeof document !== "undefined" ? document.cookie : "");
  if (!source) return "";
  for (const part of source.split(";")) {
    const trimmed = part.trim();
    const eqIndex = trimmed.indexOf("=");
    if (eqIndex <= 0) continue;
    const key = trimmed.slice(0, eqIndex).trim();
    if (key === "csrf_token") {
      try {
        return decodeURIComponent(trimmed.slice(eqIndex + 1).trim());
      } catch {
        return "";
      }
    }
  }
  return "";
}

export function isSafeRedirectPath(candidate) {
  if (typeof candidate !== "string") return false;
  const trimmed = candidate.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//")) return false;
  if (/[\r\n]/.test(trimmed)) return false;
  return true;
}

export function sanitizeHexColor(candidate, fallback = "#a855f7") {
  if (typeof candidate !== "string") return fallback;
  return /^#[0-9a-fA-F]{6}$/.test(candidate.trim()) ? candidate.trim() : fallback;
}

export function buildOidcResumeUrl(searchParams) {
  const params =
    searchParams instanceof URLSearchParams
      ? searchParams
      : new URLSearchParams(searchParams || "");
  const clientId = params.get("client_id");
  const redirectUri = params.get("redirect_uri");
  const codeChallenge = params.get("code_challenge");
  if (!clientId || !redirectUri || !codeChallenge) return null;

  const forward = new URLSearchParams();
  for (const key of [
    "client_id",
    "redirect_uri",
    "response_type",
    "scope",
    "code_challenge",
    "code_challenge_method",
    "state",
    "nonce",
  ]) {
    const val = params.get(key);
    if (val) forward.set(key, val);
  }
  if (!forward.has("response_type")) forward.set("response_type", "code");
  if (!forward.has("code_challenge_method")) {
    forward.set("code_challenge_method", "S256");
  }
  return `/oauth/authorize?${forward.toString()}`;
}
