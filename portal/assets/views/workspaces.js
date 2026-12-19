import { escapeHtml } from "../security.js";

export function renderWorkspaceSwitcher({ workspaces = [], activeWorkspaceId = "" } = {}) {
  const options = [
    `<option value=""${!activeWorkspaceId ? " selected" : ""}>Personal Account</option>`,
    ...workspaces.map(
      (ws) =>
        `<option value="${escapeHtml(ws.id)}"${ws.id === activeWorkspaceId ? " selected" : ""}>${escapeHtml(ws.name)} (${escapeHtml(ws.role)})</option>`
    ),
  ].join("");
  return `
    <label class="field">
      <span>Active Context</span>
      <select id="workspace-switcher">${options}</select>
    </label>
  `;
}

export function renderWorkspacesView({
  workspaces = [],
  activeWorkspaceId = "",
  members = [],
  inviteToken = "",
  createdInviteUrl = "",
  notice = "",
  error = "",
} = {}) {
  const activeWs = workspaces.find((ws) => ws.id === activeWorkspaceId) || null;
  const membersHtml = members
    .map(
      (m) => `
      <div class="row-between">
        <div>
          <strong>${escapeHtml(m.email)}</strong>
          <div class="muted">${escapeHtml(m.role)}</div>
        </div>
        <button type="button" class="btn btn-danger remove-member-btn" data-user-id="${escapeHtml(m.user_id)}">Remove</button>
      </div>`
    )
    .join("");

  const inviteAcceptCard = inviteToken
    ? `
    <div class="alert alert-success">
      <p>You have a workspace invitation ready to accept.</p>
      <button id="accept-invite-btn" type="button" class="btn btn-primary" data-invite="${escapeHtml(inviteToken)}" style="margin-top:8px;">
        Accept Invitation
      </button>
    </div>`
    : "";

  const activeSection = activeWs
    ? `
    <h2>${escapeHtml(activeWs.name)} (${escapeHtml(activeWs.slug)})</h2>
    <p class="muted">Your role: ${escapeHtml(activeWs.role)}</p>
    <div class="stack" style="margin-top:12px;">
      ${membersHtml || '<p class="muted">No members loaded.</p>'}
    </div>
    ${
      ["owner", "admin"].includes(activeWs.role)
        ? `
      <form id="invite-member-form" class="stack" style="margin-top:12px;">
        <label class="field"><span>Invite Email</span><input name="email" type="email" required /></label>
        <label class="field">
          <span>Role</span>
          <select name="role">
            <option value="viewer">viewer</option>
            <option value="editor">editor</option>
            <option value="admin">admin</option>
          </select>
        </label>
        <button type="submit" class="btn btn-secondary">Create Invitation</button>
      </form>
      ${createdInviteUrl ? `<div class="alert alert-success" style="word-break:break-all;">Share link: ${escapeHtml(createdInviteUrl)}</div>` : ""}`
        : ""
    }`
    : `<p class="muted">Currently viewing your Personal context. Select or create a shared workspace below.</p>`;

  return `
    <div class="row-between" style="background:transparent;padding:0 0 12px;">
      <h1>Workspaces</h1>
      <a href="/account" class="btn btn-secondary" style="width:auto;">Back to Account</a>
    </div>
    ${notice ? `<div class="alert alert-success">${escapeHtml(notice)}</div>` : ""}
    ${error ? `<div class="alert alert-error" role="alert">${escapeHtml(error)}</div>` : ""}
    ${inviteAcceptCard}
    ${renderWorkspaceSwitcher({ workspaces, activeWorkspaceId })}
    ${activeSection}
    <h2>Create Workspace</h2>
    <form id="create-workspace-form" class="stack">
      <label class="field"><span>Name</span><input name="name" type="text" required /></label>
      <label class="field"><span>Slug</span><input name="slug" type="text" placeholder="friday-movie-club" required /></label>
      <button type="submit" class="btn btn-primary">Create Workspace</button>
    </form>
  `;
}

export function attachWorkspaceHandlers(root, { api, activeWorkspaceId, reload }) {
  root.querySelector("#workspace-switcher")?.addEventListener("change", async (event) => {
    await reload({ workspaceId: String(event.currentTarget.value || "") });
  });

  root.querySelector("#create-workspace-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    try {
      const ws = await api.createWorkspace(
        String(data.get("name") || ""),
        String(data.get("slug") || "")
      );
      await reload({ workspaceId: ws.id, notice: `Created workspace ${ws.name}.` });
    } catch (err) {
      await reload({ workspaceId: activeWorkspaceId, error: err.message });
    }
  });

  root.querySelector("#invite-member-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    try {
      const inv = await api.createInvitation(
        activeWorkspaceId,
        String(data.get("email") || ""),
        String(data.get("role") || "viewer")
      );
      await reload({
        workspaceId: activeWorkspaceId,
        notice: "Invitation created.",
        createdInviteUrl: inv.invite_url || inv.token,
      });
    } catch (err) {
      await reload({ workspaceId: activeWorkspaceId, error: err.message });
    }
  });

  root.querySelector("#accept-invite-btn")?.addEventListener("click", async (event) => {
    const token = event.currentTarget.dataset.invite || "";
    try {
      const res = await api.acceptInvitation(token);
      await reload({ workspaceId: res.workspace_id, notice: "Invitation accepted." });
    } catch (err) {
      await reload({ workspaceId: activeWorkspaceId, error: err.message });
    }
  });

  root.querySelectorAll(".remove-member-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api.removeWorkspaceMember(activeWorkspaceId, btn.dataset.userId);
        await reload({ workspaceId: activeWorkspaceId, notice: "Member removed." });
      } catch (err) {
        await reload({ workspaceId: activeWorkspaceId, error: err.message });
      }
    });
  });
}
