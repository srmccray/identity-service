const ADMIN_KEY_SLOT = "identity_admin_key";

function defaultStorage() {
  if (typeof window !== "undefined" && window.sessionStorage) {
    return window.sessionStorage;
  }
  return null;
}

export function getAdminKey(storage = defaultStorage()) {
  if (!storage) return "";
  return storage.getItem(ADMIN_KEY_SLOT) || "";
}

export function setAdminKey(value, storage = defaultStorage()) {
  if (!storage) return;
  const cleaned = String(value || "").trim();
  if (cleaned) storage.setItem(ADMIN_KEY_SLOT, cleaned);
}

export function clearAdminKey(storage = defaultStorage()) {
  if (!storage) return;
  storage.removeItem(ADMIN_KEY_SLOT);
}

export function createAdminApi({
  adminKey = "",
  fetchImpl = (...args) => globalThis.fetch(...args),
} = {}) {
  async function request(path, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = {
      ...(options.headers || {}),
      "X-Admin-Key": adminKey,
    };
    if (options.body !== undefined && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    const res = await fetchImpl(path, { ...options, method, headers });
    if (res.status === 204) return null;
    const text = await res.text();
    let payload = null;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch {
        payload = { detail: text };
      }
    }
    if (!res.ok) {
      const detail = (payload && (payload.detail || payload.title)) || `HTTP ${res.status}`;
      const err = new Error(detail);
      err.status = res.status;
      throw err;
    }
    return payload;
  }

  return {
    listAuditEvents: (params = {}) => {
      const qs = new URLSearchParams();
      for (const [k, v] of Object.entries(params)) {
        if (v !== undefined && v !== null && String(v).trim() !== "") qs.set(k, String(v).trim());
      }
      const suffix = qs.toString() ? `?${qs.toString()}` : "";
      return request(`/v1/audit-events${suffix}`);
    },
    verifyAuditChain: () => request("/v1/audit-events/verify"),
    listWebhooks: () => request("/v1/admin/webhooks"),
    createWebhook: (body) =>
      request("/v1/admin/webhooks", { method: "POST", body: JSON.stringify(body) }),
    updateWebhook: (id, body) =>
      request(`/v1/admin/webhooks/${encodeURIComponent(id)}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      }),
    deleteWebhook: (id) =>
      request(`/v1/admin/webhooks/${encodeURIComponent(id)}`, { method: "DELETE" }),
    listOutbox: (status = "") => {
      const suffix = status ? `?status=${encodeURIComponent(status)}` : "";
      return request(`/v1/admin/webhooks/outbox${suffix}`);
    },
    replayOutbox: (id) =>
      request(`/v1/admin/webhooks/outbox/${encodeURIComponent(id)}/replay`, { method: "POST" }),
    dispatchOutbox: () => request("/v1/admin/webhooks/dispatch", { method: "POST" }),
    listUsers: (params = {}) => {
      const qs = new URLSearchParams();
      if (params.search) qs.set("search", String(params.search));
      if (params.is_active !== undefined && params.is_active !== "") {
        qs.set("is_active", String(params.is_active));
      }
      const suffix = qs.toString() ? `?${qs.toString()}` : "";
      return request(`/v1/admin/users${suffix}`);
    },
    setUserActive: (userId, isActive) =>
      request(`/v1/admin/users/${encodeURIComponent(userId)}`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: Boolean(isActive) }),
      }),
    revokeUserSessions: (userId) =>
      request(`/v1/admin/users/${encodeURIComponent(userId)}/revoke-sessions`, {
        method: "POST",
      }),
    listClients: () => request("/v1/admin/clients"),
    createClient: (body) =>
      request("/v1/admin/clients", { method: "POST", body: JSON.stringify(body) }),
    updateClient: (clientId, body) =>
      request(`/v1/admin/clients/${encodeURIComponent(clientId)}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      }),
    deleteClient: (clientId) =>
      request(`/v1/admin/clients/${encodeURIComponent(clientId)}`, { method: "DELETE" }),
  };
}
