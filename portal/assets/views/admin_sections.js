import { escapeHtml } from "../security.js";

export function renderAdminAuditSection({ auditItems = [], verifyResult = null, subjectFilter = "", eventFilter = "" } = {}) {
  const rows = auditItems
    .map(
      (item) => `<tr>
        <td>${escapeHtml(String(item.seq))}</td>
        <td>${escapeHtml(item.event_type || "")}</td>
        <td>${escapeHtml(item.actor_id || "-")}</td>
        <td>${escapeHtml(item.subject_id || "-")}</td>
        <td>${escapeHtml(item.occurred_at || "")}</td>
      </tr>`
    )
    .join("");
  const verifyBanner = verifyResult
    ? `<p class="notice" id="audit-verify-result">${
        verifyResult.valid
          ? `Chain valid (${escapeHtml(String(verifyResult.checked_count))} events checked).`
          : `Chain broken at seq ${escapeHtml(String(verifyResult.broken_seq))}: ${escapeHtml(verifyResult.reason || "")}`
      }</p>`
    : "";
  return `<section id="admin-tab-audit">
    <form id="admin-audit-filter-form" class="inline-form">
      <input name="event_type" placeholder="event_type" value="${escapeHtml(eventFilter)}" />
      <input name="subject_id" placeholder="subject_id" value="${escapeHtml(subjectFilter)}" />
      <button type="submit" class="btn-secondary">Filter</button>
      <button type="button" id="verify-chain-btn" class="btn-primary">Verify Hash Chain</button>
    </form>
    ${verifyBanner}
    <table class="data-table">
      <thead><tr><th>Seq</th><th>Event</th><th>Actor</th><th>Subject</th><th>Occurred</th></tr></thead>
      <tbody>${rows || '<tr><td colspan="5">No audit events.</td></tr>'}</tbody>
    </table>
  </section>`;
}

export function renderAdminWebhooksSection({ webhooks = [], outbox = [], outboxStatus = "" } = {}) {
  const hookRows = webhooks
    .map(
      (wh) => `<tr>
        <td>${escapeHtml(wh.url || "")}</td>
        <td>${escapeHtml((wh.event_types || []).join(", "))}</td>
        <td>${wh.is_active ? "Active" : "Paused"}</td>
        <td>
          <button type="button" data-action="toggle-webhook" data-id="${escapeHtml(wh.id)}" data-active="${wh.is_active ? "true" : "false"}">${wh.is_active ? "Pause" : "Enable"}</button>
          <button type="button" data-action="delete-webhook" data-id="${escapeHtml(wh.id)}">Delete</button>
        </td>
      </tr>`
    )
    .join("");
  const outboxRows = outbox
    .map(
      (item) => `<tr>
        <td>${escapeHtml(item.event_type || "")}</td>
        <td>${escapeHtml(item.status || "")}</td>
        <td>${escapeHtml(String(item.attempts ?? 0))}</td>
        <td>${escapeHtml(item.last_error || "-")}</td>
        <td>${
          item.status === "failed"
            ? `<button type="button" data-action="replay-outbox" data-id="${escapeHtml(item.id)}">Replay</button>`
            : "-"
        }</td>
      </tr>`
    )
    .join("");
  return `<section id="admin-tab-webhooks">
    <form id="admin-create-webhook-form" class="inline-form">
      <input name="url" placeholder="https://app.example.com/webhooks/identity" required />
      <input name="event_types" placeholder="user.deleted,user.updated" value="user.deleted" required />
      <button type="submit" class="btn-primary">Register Webhook</button>
      <button type="button" id="dispatch-outbox-btn" class="btn-secondary">Dispatch Pending</button>
    </form>
    <h3>Endpoints</h3>
    <table class="data-table">
      <thead><tr><th>URL</th><th>Events</th><th>Status</th><th>Actions</th></tr></thead>
      <tbody>${hookRows || '<tr><td colspan="4">No webhooks registered.</td></tr>'}</tbody>
    </table>
    <h3>Outbox / DLQ</h3>
    <form id="admin-outbox-filter-form" class="inline-form">
      <select name="status">
        <option value=""${outboxStatus === "" ? " selected" : ""}>All</option>
        <option value="pending"${outboxStatus === "pending" ? " selected" : ""}>Pending</option>
        <option value="failed"${outboxStatus === "failed" ? " selected" : ""}>Failed (DLQ)</option>
        <option value="delivered"${outboxStatus === "delivered" ? " selected" : ""}>Delivered</option>
      </select>
      <button type="submit" class="btn-secondary">Apply</button>
    </form>
    <table class="data-table">
      <thead><tr><th>Event</th><th>Status</th><th>Attempts</th><th>Last Error</th><th>Replay</th></tr></thead>
      <tbody>${outboxRows || '<tr><td colspan="5">No outbox deliveries.</td></tr>'}</tbody>
    </table>
  </section>`;
}

export function renderAdminUsersSection({ users = [], search = "" } = {}) {
  const rows = users
    .map(
      (u) => `<tr>
        <td>${escapeHtml(u.email || "")}</td>
        <td>${escapeHtml(u.id || "")}</td>
        <td>${u.is_active ? "Active" : "Disabled"}</td>
        <td>
          <button type="button" data-action="toggle-user" data-id="${escapeHtml(u.id)}" data-active="${u.is_active ? "true" : "false"}">${u.is_active ? "Disable" : "Enable"}</button>
          <button type="button" data-action="revoke-user-sessions" data-id="${escapeHtml(u.id)}">Revoke Sessions</button>
        </td>
      </tr>`
    )
    .join("");
  return `<section id="admin-tab-users">
    <form id="admin-user-search-form" class="inline-form">
      <input name="search" placeholder="Search email..." value="${escapeHtml(search)}" />
      <button type="submit" class="btn-secondary">Search</button>
    </form>
    <table class="data-table">
      <thead><tr><th>Email</th><th>ID</th><th>Status</th><th>Actions</th></tr></thead>
      <tbody>${rows || '<tr><td colspan="4">No matching users.</td></tr>'}</tbody>
    </table>
  </section>`;
}

export function renderAdminClientsSection({ clients = [] } = {}) {
  const rows = clients
    .map(
      (c) => `<tr>
        <td>${escapeHtml(c.client_id || "")}</td>
        <td>${escapeHtml(c.display_name || "")}</td>
        <td>${escapeHtml((c.redirect_uris || []).join(", "))}</td>
        <td>
          <button type="button" data-action="delete-client" data-id="${escapeHtml(c.client_id)}">Delete</button>
        </td>
      </tr>`
    )
    .join("");
  return `<section id="admin-tab-clients">
    <form id="admin-create-client-form" class="inline-form">
      <input name="client_id" placeholder="client-id" required />
      <input name="display_name" placeholder="Display Name" required />
      <input name="redirect_uris" placeholder="https://app.example.com/auth/callback" required />
      <button type="submit" class="btn-primary">Create Client</button>
    </form>
    <table class="data-table">
      <thead><tr><th>Client ID</th><th>Name</th><th>Redirect URIs</th><th>Actions</th></tr></thead>
      <tbody>${rows || '<tr><td colspan="4">No OIDC clients registered.</td></tr>'}</tbody>
    </table>
  </section>`;
}
