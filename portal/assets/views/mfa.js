import { escapeHtml } from "../security.js";

export function bytesToBase64Url(bytes) {
  let binary = "";
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  for (let i = 0; i < arr.length; i += 1) {
    binary += String.fromCharCode(arr[i]);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function base64UrlToBytes(str) {
  const padded = str.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (str.length % 4)) % 4);
  const binary = atob(padded);
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    out[i] = binary.charCodeAt(i);
  }
  return out;
}

export function renderMfaSecuritySection({
  mfaStatus = { totp_enabled: false, recovery_codes_remaining: 0 },
  passkeys = [],
  totpEnrollment = null,
  recoveryCodes = [],
} = {}) {
  const passkeyRows = passkeys
    .map(
      (pk) => `
      <div class="row-between">
        <span>${escapeHtml(pk.label || "Passkey")}</span>
        <button type="button" class="btn btn-danger delete-passkey-btn" data-id="${escapeHtml(pk.id)}">Remove</button>
      </div>`
    )
    .join("");

  const enrollBlock = totpEnrollment
    ? `
    <div class="alert alert-success">
      <div><strong>Secret:</strong> <code>${escapeHtml(totpEnrollment.secret)}</code></div>
      <div class="muted" style="word-break:break-all;margin-top:4px;">${escapeHtml(totpEnrollment.otpauth_uri)}</div>
    </div>
    <form id="totp-confirm-form" class="stack">
      <label class="field"><span>6-digit Authenticator Code</span><input name="code" type="text" inputmode="numeric" required /></label>
      <button type="submit" class="btn btn-primary">Confirm TOTP</button>
    </form>`
    : "";

  const codesBlock =
    recoveryCodes.length > 0
      ? `<div class="alert alert-success"><strong>Save these recovery codes once:</strong><pre style="margin-top:6px;">${recoveryCodes.map(escapeHtml).join("\n")}</pre></div>`
      : "";

  return `
    <h2>Security (MFA &amp; Passkeys)</h2>
    <div class="row-between">
      <span>TOTP Authenticator (${mfaStatus.totp_enabled ? `Enabled · ${mfaStatus.recovery_codes_remaining} recovery code(s)` : "Disabled"})</span>
      ${
        mfaStatus.totp_enabled
          ? `<button id="disable-totp-btn" type="button" class="btn btn-danger">Disable</button>`
          : `<button id="enroll-totp-btn" type="button" class="btn btn-secondary" style="width:auto;">Enable TOTP</button>`
      }
    </div>
    ${enrollBlock}
    ${codesBlock}
    <div class="stack" style="margin-top:12px;">
      ${passkeyRows || '<p class="muted">No passkeys registered.</p>'}
      <button id="register-passkey-btn" type="button" class="btn btn-secondary">Register Passkey</button>
    </div>
  `;
}

export function renderMfaChallengeView({ challengeToken = "", error = "" } = {}) {
  return `
    <h1>Two-Factor Verification</h1>
    <p class="muted">Enter your 6-digit authenticator code or a single-use recovery code.</p>
    ${error ? `<div class="alert alert-error" role="alert">${escapeHtml(error)}</div>` : ""}
    <form id="mfa-challenge-form" class="stack" data-challenge="${escapeHtml(challengeToken)}">
      <label class="field"><span>Verification Code</span><input name="code" type="text" autocomplete="one-time-code" required /></label>
      <button type="submit" class="btn btn-primary">Verify &amp; Continue</button>
    </form>
  `;
}

export function attachMfaChallengeHandlers(root, { api, challengeToken, onSuccess }) {
  root.querySelector("#mfa-challenge-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    try {
      await api.verifyTotp(String(data.get("code") || ""), challengeToken);
      onSuccess();
    } catch (err) {
      const box = root.querySelector(".alert-error");
      if (box) box.textContent = err.message;
      else event.currentTarget.insertAdjacentHTML("beforebegin", `<div class="alert alert-error" role="alert">${escapeHtml(err.message)}</div>`);
    }
  });
}

export function attachMfaSecurityHandlers(root, { api, reload }) {
  root.querySelector("#enroll-totp-btn")?.addEventListener("click", async () => {
    try {
      const enrollment = await api.enrollTotp();
      await reload("Scan or enter secret to confirm TOTP.", "", { totpEnrollment: enrollment });
    } catch (err) {
      await reload("", err.message);
    }
  });

  root.querySelector("#totp-confirm-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    try {
      const res = await api.confirmTotp(String(data.get("code") || ""));
      await reload("TOTP MFA enabled.", "", { recoveryCodes: res.recovery_codes || [] });
    } catch (err) {
      await reload("", err.message);
    }
  });

  root.querySelector("#disable-totp-btn")?.addEventListener("click", async () => {
    try {
      await api.disableTotp();
      await reload("TOTP MFA disabled.");
    } catch (err) {
      await reload("", err.message);
    }
  });

  root.querySelectorAll(".delete-passkey-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api.deletePasskey(btn.dataset.id);
        await reload("Passkey removed.");
      } catch (err) {
        await reload("", err.message);
      }
    });
  });

  root.querySelector("#register-passkey-btn")?.addEventListener("click", async () => {
    if (typeof navigator === "undefined" || !navigator.credentials?.create) {
      await reload("", "Passkeys are not supported in this browser.");
      return;
    }
    try {
      const options = await api.beginPasskeyRegistration();
      const publicKey = {
        ...options,
        challenge: base64UrlToBytes(options.challenge),
        user: { ...options.user, id: base64UrlToBytes(options.user.id) },
      };
      const cred = await navigator.credentials.create({ publicKey });
      const payload = {
        id: cred.id,
        rawId: bytesToBase64Url(cred.rawId),
        type: cred.type,
        response: {
          attestationObject: bytesToBase64Url(cred.response.attestationObject),
          clientDataJSON: bytesToBase64Url(cred.response.clientDataJSON),
        },
      };
      await api.finishPasskeyRegistration(options.challenge, payload, "Browser Passkey");
      await reload("Passkey registered.");
    } catch (err) {
      await reload("", err.message);
    }
  });
}
