import { escapeHtml } from "../security.js";
import { attachMfaSecurityHandlers, renderMfaSecuritySection } from "./mfa.js";
import { renderWorkspaceSwitcher } from "./workspaces.js";

export function renderAccountView({
  profile,
  sessions = [],
  workspaces = [],
  mfaStatus = { totp_enabled: false, recovery_codes_remaining: 0 },
  passkeys = [],
  totpEnrollment = null,
  recoveryCodes = [],
  notice = "",
  error = "",
  passwordAuthEnabled = true,
}) {
  const hasGoogle = (profile.linked_identities || []).some((i) => i.provider === "google");
  const passwordSection = passwordAuthEnabled
    ? `
    <h2>${profile.has_password ? "Change Password" : "Set Password"}</h2>
    <form id="password-form" class="stack">
      ${
        profile.has_password
          ? `<label class="field"><span>Current Password</span><input name="current_password" type="password" required /></label>`
          : ""
      }
      <label class="field">
        <span>New Password</span>
        <input name="new_password" type="password" minlength="8" required />
      </label>
      <button type="submit" class="btn btn-primary">${profile.has_password ? "Change Password" : "Set Password"}</button>
    </form>`
    : "";
  const sessionsHtml = sessions
    .map(
      (item) => `
      <div class="row-between">
        <div>
          <strong>${escapeHtml(item.client_id)}</strong>
          <div class="muted">${escapeHtml(item.kind)}</div>
        </div>
        <button type="button" class="btn btn-danger revoke-session-btn" data-id="${escapeHtml(item.id)}">
          Revoke
        </button>
      </div>`
    )
    .join("");

  return `
    <div class="row-between" style="background:transparent;padding:0 0 12px;">
      <div>
        <h1>Account Portal</h1>
        <p class="muted">${escapeHtml(profile.email)}</p>
      </div>
      <button id="logout-btn" type="button" class="btn btn-secondary" style="width:auto;">Sign Out</button>
    </div>
    ${notice ? `<div class="alert alert-success">${escapeHtml(notice)}</div>` : ""}
    ${error ? `<div class="alert alert-error" role="alert">${escapeHtml(error)}</div>` : ""}

    <h2>Connected Accounts</h2>
    <div class="row-between">
      <span>Google (${hasGoogle ? "Linked" : "Not linked"})</span>
      ${
        hasGoogle
          ? `<button id="unlink-google-btn" type="button" class="btn btn-danger">Unlink</button>`
          : `<button id="link-google-btn" type="button" class="btn btn-secondary" style="width:auto;">Link Google</button>`
      }
    </div>

    <h2>Workspaces</h2>
    ${renderWorkspaceSwitcher({ workspaces, activeWorkspaceId: "" })}
    <a href="/workspaces" class="btn btn-secondary" style="margin-top:8px;">Manage Workspaces &amp; Invitations</a>

    ${renderMfaSecuritySection({ mfaStatus, passkeys, totpEnrollment, recoveryCodes })}

    ${passwordSection}

    <h2>Active Sessions (${sessions.length})</h2>
    <div class="stack">
      ${sessionsHtml || '<p class="muted">No active sessions found.</p>'}
      <button id="revoke-others-btn" type="button" class="btn btn-secondary">Revoke Other Sessions</button>
    </div>

    <h2>Danger Zone</h2>
    <button id="delete-account-btn" type="button" class="btn btn-danger">Delete Account</button>
  `;
}

export function attachAccountHandlers(root, { api, navigate, redirect, reload }) {
  root.querySelector("#logout-btn")?.addEventListener("click", async () => {
    await api.logout();
    navigate("/login");
  });

  root.querySelector("#link-google-btn")?.addEventListener("click", async () => {
    const resp = await api.getGoogleLinkUrl("/account");
    redirect(resp.authorization_url);
  });

  root.querySelector("#unlink-google-btn")?.addEventListener("click", async () => {
    try {
      await api.unlinkIdentity("google");
      await reload("Google identity unlinked.");
    } catch (err) {
      await reload("", err.message);
    }
  });

  root.querySelector("#password-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    try {
      await api.setPassword(
        String(data.get("new_password") || ""),
        data.get("current_password") ? String(data.get("current_password")) : null
      );
      await reload("Password updated.");
    } catch (err) {
      await reload("", err.message);
    }
  });

  root.querySelectorAll(".revoke-session-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api.revokeSession(btn.dataset.id);
      await reload("Session revoked.");
    });
  });

  root.querySelector("#revoke-others-btn")?.addEventListener("click", async () => {
    const res = await api.revokeOtherSessions();
    await reload(`Revoked ${res.revoked_count} other session(s).`);
  });

  root.querySelector("#delete-account-btn")?.addEventListener("click", async () => {
    await api.deleteAccount();
    navigate("/login");
  });

  attachMfaSecurityHandlers(root, { api, reload });
}
