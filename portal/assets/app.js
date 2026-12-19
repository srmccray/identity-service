import { createPortalApi } from "./api.js";
import { sanitizeHexColor } from "./security.js";
import { attachAccountHandlers, renderAccountView } from "./views/account.js";
import { attachLoginHandlers, renderLoginView } from "./views/login.js";
import { attachRegisterHandlers, renderRegisterView } from "./views/register.js";
import {
  attachResetHandlers,
  renderForgotPasswordView,
  renderResetConfirmView,
} from "./views/reset.js";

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

  if (passwordAuthEnabled && pathname === "/register") {
    root.innerHTML = renderRegisterView({ branding, error: errorParam, query });
    attachRegisterHandlers(root, { api, searchParams, navigate, redirect });
    return;
  }
  if (passwordAuthEnabled && pathname === "/forgot-password") {
    root.innerHTML = renderForgotPasswordView({ error: errorParam });
    attachResetHandlers(root, { api, navigate });
    return;
  }
  if (passwordAuthEnabled && pathname === "/reset-password") {
    root.innerHTML = renderResetConfirmView({
      token: searchParams.get("token") || "",
      error: errorParam,
    });
    attachResetHandlers(root, { api, navigate });
    return;
  }
  if (pathname === "/account" || pathname === "/") {
    try {
      const [profile, sessionList] = await Promise.all([api.getMe(), api.getSessions()]);
      const reload = async (notice = "", errMsg = "") => {
        const [p, s] = await Promise.all([api.getMe(), api.getSessions()]);
        root.innerHTML = renderAccountView({
          profile: p,
          sessions: s.items || [],
          notice,
          error: errMsg,
          passwordAuthEnabled,
        });
        attachAccountHandlers(root, { api, navigate, redirect, reload });
      };
      root.innerHTML = renderAccountView({
        profile,
        sessions: sessionList.items || [],
        notice: searchParams.get("linked") === "success" ? "Google account linked." : "",
        error: errorParam,
        passwordAuthEnabled,
      });
      attachAccountHandlers(root, { api, navigate, redirect, reload });
      return;
    } catch {
      if (pathname === "/account") {
        navigate("/login");
        return;
      }
    }
  }

  root.innerHTML = renderLoginView({ branding, error: errorParam, query, passwordAuthEnabled });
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
