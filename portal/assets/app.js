import { createPortalApi } from "./api.js";
import { buildOidcResumeUrl, isSafeRedirectPath, sanitizeHexColor } from "./security.js";
import { attachAccountHandlers, renderAccountView } from "./views/account.js";
import { mountAdminConsole } from "./views/admin.js";
import { attachLoginHandlers, renderLoginView } from "./views/login.js";
import { attachMfaChallengeHandlers, renderMfaChallengeView } from "./views/mfa.js";
import { attachRegisterHandlers, renderRegisterView } from "./views/register.js";
import {
  attachResetHandlers,
  renderForgotPasswordView,
  renderResetConfirmView,
} from "./views/reset.js";
import { attachWorkspaceHandlers, renderWorkspacesView } from "./views/workspaces.js";

export async function renderPortalApp({
  root = document.getElementById("portal-root"),
  pathname = window.location.pathname,
  search = window.location.search,
  api = createPortalApi(),
  navigate = (path) => {
    window.history.pushState({}, "", path);
    void renderPortalApp({ root, pathname: new URL(path, window.location.origin).pathname, search: new URL(path, window.location.origin).search, api });
  },
  redirect = (url) => {
    window.location.assign(url);
  },
} = {}) {
  const searchParams = new URLSearchParams(search);
  const clientId = searchParams.get("client_id");
  let branding = null;
  if (clientId) {
    try {
      branding = await api.getClientBranding(clientId);
      if (branding?.accent_color && typeof document !== "undefined") {
        document.documentElement.style.setProperty(
          "--brand-accent",
          sanitizeHexColor(branding.accent_color)
        );
      }
    } catch {
      branding = null;
    }
  }

  const query = searchParams.toString();
  const errorParam = searchParams.get("error") || "";
  let authConfig = { password_auth_enabled: true, google_auth_enabled: true };
  if (typeof api.getAuthConfig === "function") {
    try {
      authConfig = await api.getAuthConfig();
    } catch {
      authConfig = { password_auth_enabled: true, google_auth_enabled: true };
    }
  }
  const passwordAuthEnabled = authConfig?.password_auth_enabled !== false;
  const clientAllowed = Array.isArray(branding?.allowed_auth_methods)
    ? branding.allowed_auth_methods
    : null;
  const idpHint = (searchParams.get("idp_hint") || "").toLowerCase();
  const effectivePasswordEnabled =
    passwordAuthEnabled &&
    (!clientAllowed || clientAllowed.includes("password")) &&
    idpHint !== "google";
  const effectivePasskeyEnabled =
    (!clientAllowed || clientAllowed.includes("passkey")) && idpHint !== "google";

  if (effectivePasswordEnabled && pathname === "/register") {
    root.innerHTML = renderRegisterView({ branding, error: errorParam, query });
    attachRegisterHandlers(root, { api, searchParams, navigate, redirect });
    return;
  }
  if (effectivePasswordEnabled && pathname === "/forgot-password") {
    root.innerHTML = renderForgotPasswordView({ error: errorParam });
    attachResetHandlers(root, { api, navigate });
    return;
  }
  if (effectivePasswordEnabled && pathname === "/reset-password") {
    root.innerHTML = renderResetConfirmView({
      token: searchParams.get("token") || "",
      error: errorParam,
    });
    attachResetHandlers(root, { api, navigate });
    return;
  }
  if (pathname === "/admin") {
    await mountAdminConsole({ root, navigate });
    return;
  }
  if (pathname === "/mfa-challenge") {
    const challengeToken = searchParams.get("challenge") || "";
    root.innerHTML = renderMfaChallengeView({ challengeToken, error: errorParam });
    attachMfaChallengeHandlers(root, {
      api,
      challengeToken,
      onSuccess: () => {
        const oidcResume = buildOidcResumeUrl(searchParams);
        if (oidcResume) redirect(oidcResume);
        else if (isSafeRedirectPath(searchParams.get("next"))) redirect(searchParams.get("next"));
        else navigate("/account");
      },
    });
    return;
  }
  if (pathname === "/workspaces") {
    const inviteToken = searchParams.get("invite") || "";
    const reloadWorkspaces = async ({ workspaceId = "", notice = "", error = "", createdInviteUrl = "" } = {}) => {
      const wsList = (await api.listWorkspaces()).items || [];
      const activeId = workspaceId || "";
      const members = activeId ? ((await api.listWorkspaceMembers(activeId)).items || []) : [];
      root.innerHTML = renderWorkspacesView({
        workspaces: wsList,
        activeWorkspaceId: activeId,
        members,
        inviteToken,
        createdInviteUrl,
        notice,
        error,
      });
      attachWorkspaceHandlers(root, { api, activeWorkspaceId: activeId, reload: reloadWorkspaces });
    };
    try {
      await reloadWorkspaces();
      return;
    } catch {
      navigate("/login");
      return;
    }
  }
  if (pathname === "/account" || pathname === "/") {
    try {
      const loadAccount = async (notice = "", errMsg = "", extra = {}) => {
        const [p, s, ws, mfa, pks] = await Promise.all([
          api.getMe(),
          api.getSessions(),
          api.listWorkspaces ? api.listWorkspaces().catch(() => ({ items: [] })) : Promise.resolve({ items: [] }),
          api.getMfaStatus ? api.getMfaStatus().catch(() => ({ totp_enabled: false, recovery_codes_remaining: 0 })) : Promise.resolve({ totp_enabled: false, recovery_codes_remaining: 0 }),
          api.listPasskeys ? api.listPasskeys().catch(() => ({ items: [] })) : Promise.resolve({ items: [] }),
        ]);
        root.innerHTML = renderAccountView({
          profile: p,
          sessions: s.items || [],
          workspaces: ws.items || [],
          mfaStatus: mfa,
          passkeys: pks.items || [],
          totpEnrollment: extra.totpEnrollment || null,
          recoveryCodes: extra.recoveryCodes || [],
          notice,
          error: errMsg,
          passwordAuthEnabled,
        });
        attachAccountHandlers(root, { api, navigate, redirect, reload: loadAccount });
      };
      await loadAccount(
        searchParams.get("linked") === "success" ? "Google account linked." : "",
        errorParam
      );
      return;
    } catch {
      if (pathname === "/account") {
        navigate("/login");
        return;
      }
    }
  }

  root.innerHTML = renderLoginView({
    branding,
    error: errorParam,
    query,
    passwordAuthEnabled: effectivePasswordEnabled,
    passkeyAuthEnabled: effectivePasskeyEnabled,
  });
  attachLoginHandlers(root, { api, searchParams, navigate, redirect });
}

if (typeof window !== "undefined" && typeof document !== "undefined") {
  window.addEventListener("DOMContentLoaded", () => {
    void renderPortalApp();
  });
  window.addEventListener("popstate", () => {
    void renderPortalApp();
  });
}
