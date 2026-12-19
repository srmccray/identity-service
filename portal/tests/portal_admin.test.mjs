import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  clearAdminKey,
  createAdminApi,
  getAdminKey,
  setAdminKey,
} from "../assets/api_admin.js";
import {
  renderAdminAuditSection,
  renderAdminClientsSection,
  renderAdminUsersSection,
  renderAdminWebhooksSection,
} from "../assets/views/admin_sections.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const assetsRoot = path.resolve(__dirname, "../assets");

function makeMemoryStorage() {
  const data = new Map();
  return {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
    removeItem: (k) => data.delete(k),
  };
}

test("admin portal files never use localStorage or hardcoded secrets", () => {
  for (const rel of ["api_admin.js", "views/admin.js", "views/admin_sections.js"]) {
    const src = fs.readFileSync(path.join(assetsRoot, rel), "utf8");
    assert.equal(src.includes("localStorage"), false, `${rel} must not use localStorage`);
    assert.equal(src.includes("document.cookie"), false, `${rel} must not write cookies`);
    assert.equal(src.includes("data-token="), false, `${rel} must not use data-token`);
  }
});

test("admin key helpers store exclusively in sessionStorage and clear on lock", () => {
  const storage = makeMemoryStorage();
  assert.equal(getAdminKey(storage), "");
  setAdminKey("  op-key-123  ", storage);
  assert.equal(getAdminKey(storage), "op-key-123");
  clearAdminKey(storage);
  assert.equal(getAdminKey(storage), "");
});

test("createAdminApi attaches X-Admin-Key header on requests", async () => {
  const seen = [];
  const api = createAdminApi({
    adminKey: "op-key-test",
    fetchImpl: async (url, init) => {
      seen.push({ url, headers: init.headers });
      return { ok: true, status: 200, text: async () => '{"items":[]}' };
    },
  });
  await api.listAuditEvents({ subject_id: "u-1", order: "desc" });
  assert.equal(seen[0].url, "/v1/audit-events?subject_id=u-1&order=desc");
  assert.equal(seen[0].headers["X-Admin-Key"], "op-key-test");
});

test("admin tab renderers escape XSS payloads cleanly", () => {
  const auditHtml = renderAdminAuditSection({
    auditItems: [{ seq: 1, event_type: "<img src=x onerror=alert(1)>", actor_id: "a", subject_id: "s", occurred_at: "now" }],
    verifyResult: { valid: true, checked_count: 1 },
  });
  assert.equal(auditHtml.includes("<img src=x"), false);
  assert.ok(auditHtml.includes("&lt;img src=x onerror=alert(1)&gt;"));

  const whHtml = renderAdminWebhooksSection({
    webhooks: [{ id: "wh-1", url: "https://example.com/<script>", event_types: ["user.deleted"], is_active: true }],
    outbox: [{ id: "ob-1", event_type: "user.deleted", status: "failed", attempts: 5, last_error: "<b>err</b>" }],
  });
  assert.equal(whHtml.includes("<script>"), false);
  assert.ok(whHtml.includes('data-action="replay-outbox"'));

  const usersHtml = renderAdminUsersSection({
    users: [{ id: "u-1", email: "<script>bad</script>@example.com", is_active: true }],
  });
  assert.equal(usersHtml.includes("<script>"), false);

  const clientsHtml = renderAdminClientsSection({
    clients: [{ client_id: "app-1", display_name: "<b>App</b>", redirect_uris: ["https://a.example.com/cb"] }],
  });
  assert.equal(clientsHtml.includes("<b>App</b>"), false);
});
