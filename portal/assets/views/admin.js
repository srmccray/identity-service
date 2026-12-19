import { clearAdminKey, createAdminApi, getAdminKey, setAdminKey } from "../api_admin.js";
import { escapeHtml } from "../security.js";
import {
  renderAdminAuditSection,
  renderAdminClientsSection,
  renderAdminUsersSection,
  renderAdminWebhooksSection,
} from "./admin_sections.js";

export function renderAdminUnlockView({ error = "" } = {}) {
  const errHtml = error ? `<p class="error" id="admin-error">${escapeHtml(error)}</p>` : "";
  return `<div class="card admin-unlock">
    <h1>Admin Operations Console</h1>
    <p class="subtitle">Enter your operator admin key. It is stored only in sessionStorage and cleared on Lock or tab close.</p>
    ${errHtml}
    <form id="admin-unlock-form">
      <label for="admin-key-input">Admin API Key</label>
      <input id="admin-key-input" name="admin_key" type="password" autocomplete="off" required />
      <button type="submit" class="btn-primary">Unlock Console</button>
    </form>
    <p class="footer-links"><a href="/account" id="back-account-link">Back to Account</a></p>
  </div>`;
}

export function renderAdminConsoleView({
  tab = "audit",
  notice = "",
  error = "",
  state = {},
} = {}) {
  const noticeHtml = notice ? `<p class="notice">${escapeHtml(notice)}</p>` : "";
  const errHtml = error ? `<p class="error">${escapeHtml(error)}</p>` : "";
  const tabs = [
    ["audit", "Audit Log"],
    ["webhooks", "Webhooks & DLQ"],
    ["users", "Users"],
    ["clients", "OIDC Clients"],
  ]
    .map(
      ([id, label]) =>
        `<button type="button" data-tab="${id}" class="${tab === id ? "btn-primary" : "btn-secondary"}">${label}</button>`
    )
    .join(" ");

  let body = "";
  if (tab === "audit") body = renderAdminAuditSection(state);
  else if (tab === "webhooks") body = renderAdminWebhooksSection(state);
  else if (tab === "users") body = renderAdminUsersSection(state);
  else if (tab === "clients") body = renderAdminClientsSection(state);

  return `<div class="card admin-console">
    <div class="admin-header">
      <h1>Admin Operations Console</h1>
      <button type="button" id="admin-lock-btn" class="btn-secondary">Lock Console</button>
    </div>
    <div class="admin-tabs">${tabs}</div>
    ${noticeHtml}${errHtml}
    ${body}
  </div>`;
}

export async function mountAdminConsole({
  root,
  navigate = () => {},
  apiFactory = (opts) => createAdminApi(opts),
  storage,
} = {}) {
  const state = {
    tab: "audit",
    auditItems: [],
    verifyResult: null,
    subjectFilter: "",
    eventFilter: "",
    webhooks: [],
    outbox: [],
    outboxStatus: "",
    users: [],
    search: "",
    clients: [],
  };

  async function renderUnlock(error = "") {
    root.innerHTML = renderAdminUnlockView({ error });
    root.querySelector("#back-account-link")?.addEventListener("click", (ev) => {
      ev.preventDefault();
      navigate("/account");
    });
    root.querySelector("#admin-unlock-form")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const value = new FormData(ev.currentTarget).get("admin_key");
      const api = apiFactory({ adminKey: String(value || "").trim() });
      try {
        await api.listAuditEvents({ order: "desc", limit: 25 });
        setAdminKey(value, storage);
        await loadAndRender();
      } catch (err) {
        await renderUnlock(err?.message || "Invalid admin key.");
      }
    });
  }

  async function loadAndRender(notice = "", error = "") {
    const key = getAdminKey(storage);
    if (!key) {
      await renderUnlock();
      return;
    }
    const api = apiFactory({ adminKey: key });
    try {
      if (state.tab === "audit") {
        const res = await api.listAuditEvents({
          event_type: state.eventFilter,
          subject_id: state.subjectFilter,
          order: "desc",
          limit: 50,
        });
        state.auditItems = res.items || [];
      } else if (state.tab === "webhooks") {
        const [hooks, box] = await Promise.all([
          api.listWebhooks(),
          api.listOutbox(state.outboxStatus),
        ]);
        state.webhooks = hooks.items || [];
        state.outbox = box.items || [];
      } else if (state.tab === "users") {
        const res = await api.listUsers({ search: state.search });
        state.users = res.items || [];
      } else if (state.tab === "clients") {
        const res = await api.listClients();
        state.clients = res.items || [];
      }
    } catch (err) {
      if (err?.status === 401 || err?.status === 403) {
        clearAdminKey(storage);
        await renderUnlock("Admin key rejected or expired.");
        return;
      }
      error = err?.message || "Failed to load admin data.";
    }

    root.innerHTML = renderAdminConsoleView({ tab: state.tab, notice, error, state });
    root.querySelector("#admin-lock-btn")?.addEventListener("click", () => {
      clearAdminKey(storage);
      void renderUnlock();
    });
    root.querySelectorAll("[data-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.tab = btn.getAttribute("data-tab") || "audit";
        void loadAndRender();
      });
    });

    root.querySelector("#admin-audit-filter-form")?.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.currentTarget);
      state.eventFilter = String(fd.get("event_type") || "").trim();
      state.subjectFilter = String(fd.get("subject_id") || "").trim();
      void loadAndRender();
    });
    root.querySelector("#verify-chain-btn")?.addEventListener("click", async () => {
      try {
        state.verifyResult = await api.verifyAuditChain();
        await loadAndRender("Audit chain verified.");
      } catch (err) {
        await loadAndRender("", err?.message || "Verification failed.");
      }
    });
    root.querySelector("#admin-create-webhook-form")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.currentTarget);
      const url = String(fd.get("url") || "").trim();
      const types = String(fd.get("event_types") || "")
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      try {
        await api.createWebhook({ url, event_types: types });
        await loadAndRender("Webhook registered.");
      } catch (err) {
        await loadAndRender("", err?.message || "Failed to register webhook.");
      }
    });
    root.querySelector("#admin-outbox-filter-form")?.addEventListener("submit", (ev) => {
      ev.preventDefault();
      state.outboxStatus = String(new FormData(ev.currentTarget).get("status") || "");
      void loadAndRender();
    });
    root.querySelector("#dispatch-outbox-btn")?.addEventListener("click", async () => {
      try {
        const res = await api.dispatchOutbox();
        await loadAndRender(`Dispatched: ${res.delivered} delivered, ${res.failed} failed.`);
      } catch (err) {
        await loadAndRender("", err?.message || "Dispatch failed.");
      }
    });
    root.querySelector("#admin-user-search-form")?.addEventListener("submit", (ev) => {
      ev.preventDefault();
      state.search = String(new FormData(ev.currentTarget).get("search") || "").trim();
      void loadAndRender();
    });
    root.querySelector("#admin-create-client-form")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.currentTarget);
      const redirectUris = String(fd.get("redirect_uris") || "")
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      try {
        await api.createClient({
          client_id: String(fd.get("client_id") || "").trim(),
          display_name: String(fd.get("display_name") || "").trim(),
          redirect_uris: redirectUris,
        });
        await loadAndRender("OIDC client created.");
      } catch (err) {
        await loadAndRender("", err?.message || "Failed to create client.");
      }
    });

    root.querySelectorAll("[data-action]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const action = btn.getAttribute("data-action");
        const id = btn.getAttribute("data-id") || "";
        const isActive = btn.getAttribute("data-active") === "true";
        try {
          if (action === "toggle-webhook") await api.updateWebhook(id, { is_active: !isActive });
          else if (action === "delete-webhook") await api.deleteWebhook(id);
          else if (action === "replay-outbox") await api.replayOutbox(id);
          else if (action === "toggle-user") await api.setUserActive(id, !isActive);
          else if (action === "revoke-user-sessions") await api.revokeUserSessions(id);
          else if (action === "delete-client") await api.deleteClient(id);
          await loadAndRender("Action completed.");
        } catch (err) {
          await loadAndRender("", err?.message || "Action failed.");
        }
      });
    });
  }

  await loadAndRender();
}
