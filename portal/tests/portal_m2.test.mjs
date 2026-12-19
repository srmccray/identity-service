import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { renderWorkspacesView } from "../assets/views/workspaces.js";
import {
  base64UrlToBytes,
  bytesToBase64Url,
  renderMfaChallengeView,
  renderMfaSecuritySection,
} from "../assets/views/mfa.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const assetsRoot = path.resolve(__dirname, "../assets");

test("Milestone 2 portal files contain zero localStorage or sessionStorage usage", () => {
  for (const rel of ["api_m2.js", "views/workspaces.js", "views/mfa.js"]) {
    const src = fs.readFileSync(path.join(assetsRoot, rel), "utf8");
    assert.equal(src.includes("localStorage"), false, `${rel} must not use localStorage`);
    assert.equal(src.includes("sessionStorage"), false, `${rel} must not use sessionStorage`);
  }
});

test("workspaces view renders switcher, escapes XSS payloads, and surfaces invite accept card", () => {
  const html = renderWorkspacesView({
    workspaces: [{ id: "ws-1", name: '<img src=x onerror=alert(1)>', slug: "club", role: "owner" }],
    activeWorkspaceId: "ws-1",
    members: [{ user_id: "u-1", email: "marcus@example.com", role: "owner" }],
    inviteToken: "wsinv_test_token",
  });
  assert.ok(html.includes("workspace-switcher"));
  assert.equal(html.includes("<img src=x"), false);
  assert.ok(html.includes("&lt;img src=x onerror=alert(1)&gt;"));
  assert.ok(html.includes("accept-invite-btn"));
  assert.ok(html.includes("wsinv_test_token"));
});

test("MFA views render TOTP enrollment, one-time recovery codes, passkeys, and step-up form safely", () => {
  const sec = renderMfaSecuritySection({
    mfaStatus: { totp_enabled: false, recovery_codes_remaining: 0 },
    passkeys: [{ id: "pk-1", label: "<script>bad</script>" }],
    totpEnrollment: { secret: "JBSWY3DPEHPK3PXP", otpauth_uri: "otpauth://totp/test" },
    recoveryCodes: ["AAAAA-BBBBB", "CCCCC-DDDDD"],
  });
  assert.ok(sec.includes("JBSWY3DPEHPK3PXP"));
  assert.ok(sec.includes("AAAAA-BBBBB"));
  assert.equal(sec.includes("<script>"), false);
  assert.ok(sec.includes("&lt;script&gt;bad&lt;/script&gt;"));

  const challenge = renderMfaChallengeView({ challengeToken: "mfac_abc" });
  assert.ok(challenge.includes("mfa-challenge-form"));
  assert.ok(challenge.includes("mfac_abc"));
});

test("base64url helpers round-trip arbitrary byte arrays", () => {
  const sample = new Uint8Array([0, 1, 2, 127, 128, 250, 255]);
  const encoded = bytesToBase64Url(sample);
  assert.equal(encoded.includes("+"), false);
  assert.equal(encoded.includes("/"), false);
  assert.equal(encoded.includes("="), false);
  assert.deepEqual(Array.from(base64UrlToBytes(encoded)), Array.from(sample));
});
