import { buildOidcResumeUrl, escapeHtml } from "../security.js";
import { renderBrandingHeader } from "./login.js";

export function renderRegisterView({ branding = null, error = "", query = "" } = {}) {
  const qsSuffix = query ? `?${query}` : "";
  return `
    ${renderBrandingHeader(branding, "Create account for")}
    ${error ? `<div class="alert alert-error" role="alert">${escapeHtml(error)}</div>` : ""}
    <form id="register-form" class="stack">
      <label class="field">
        <span>Email</span>
        <input name="email" type="email" autocomplete="email" required />
      </label>
      <label class="field">
        <span>Password (min 8 chars)</span>
        <input name="password" type="password" minlength="8" autocomplete="new-password" required />
      </label>
      <button type="submit" class="btn btn-primary">Create Account</button>
    </form>
    <div class="portal-links">
      <a href="/login${escapeHtml(qsSuffix)}">Already have an account? Sign in</a>
    </div>
  `;
}

export function attachRegisterHandlers(root, { api, searchParams, navigate, redirect }) {
  const form = root.querySelector("#register-form");
  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = new FormData(form);
    const email = String(data.get("email") || "");
    const password = String(data.get("password") || "");
    try {
      await api.register(email, password);
      await api.login(email, password);
      const oidcResume = buildOidcResumeUrl(searchParams);
      if (oidcResume) {
        redirect(oidcResume);
        return;
      }
      navigate("/account");
    } catch (err) {
      form.insertAdjacentHTML(
        "beforebegin",
        `<div class="alert alert-error" role="alert">${escapeHtml(err.message)}</div>`
      );
    }
  });
}
