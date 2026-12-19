import { escapeHtml } from "../security.js";

export function renderForgotPasswordView({ message = "", error = "" } = {}) {
  return `
    <h1>Reset Password</h1>
    <p class="muted">Enter your email to receive a single-use password reset token.</p>
    ${message ? `<div class="alert alert-success">${escapeHtml(message)}</div>` : ""}
    ${error ? `<div class="alert alert-error" role="alert">${escapeHtml(error)}</div>` : ""}
    <form id="forgot-form" class="stack">
      <label class="field">
        <span>Email</span>
        <input name="email" type="email" autocomplete="email" required />
      </label>
      <button type="submit" class="btn btn-primary">Send Reset Link</button>
    </form>
    <div class="portal-links">
      <a href="/login">Back to sign in</a>
      <a href="/reset-password">Have a token?</a>
    </div>
  `;
}

export function renderResetConfirmView({ token = "", message = "", error = "" } = {}) {
  return `
    <h1>Choose a New Password</h1>
    ${message ? `<div class="alert alert-success">${escapeHtml(message)}</div>` : ""}
    ${error ? `<div class="alert alert-error" role="alert">${escapeHtml(error)}</div>` : ""}
    <form id="reset-confirm-form" class="stack">
      <label class="field">
        <span>Reset Token</span>
        <input name="token" type="text" value="${escapeHtml(token)}" required />
      </label>
      <label class="field">
        <span>New Password</span>
        <input name="new_password" type="password" minlength="8" autocomplete="new-password" required />
      </label>
      <button type="submit" class="btn btn-primary">Update Password</button>
    </form>
    <div class="portal-links">
      <a href="/login">Back to sign in</a>
    </div>
  `;
}

export function attachResetHandlers(root, { api, navigate }) {
  const forgotForm = root.querySelector("#forgot-form");
  forgotForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = new FormData(forgotForm);
    await api.requestPasswordReset(String(data.get("email") || ""));
    forgotForm.insertAdjacentHTML(
      "beforebegin",
      `<div class="alert alert-success">If an account exists for that email, a reset link has been sent.</div>`
    );
  });

  const confirmForm = root.querySelector("#reset-confirm-form");
  confirmForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = new FormData(confirmForm);
    try {
      await api.confirmPasswordReset(
        String(data.get("token") || ""),
        String(data.get("new_password") || "")
      );
      navigate("/login");
    } catch (err) {
      confirmForm.insertAdjacentHTML(
        "beforebegin",
        `<div class="alert alert-error" role="alert">${escapeHtml(err.message)}</div>`
      );
    }
  });
}
