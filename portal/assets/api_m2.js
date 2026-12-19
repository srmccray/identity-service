export function createMilestone2Api(request) {
  return {
    listWorkspaces: () => request("/v1/workspaces"),
    createWorkspace: (name, slug) =>
      request("/v1/workspaces", {
        method: "POST",
        body: JSON.stringify({ name, slug }),
      }),
    listWorkspaceMembers: (workspaceId) =>
      request(`/v1/workspaces/${encodeURIComponent(workspaceId)}/members`),
    removeWorkspaceMember: (workspaceId, userId) =>
      request(
        `/v1/workspaces/${encodeURIComponent(workspaceId)}/members/${encodeURIComponent(userId)}`,
        { method: "DELETE" }
      ),
    createInvitation: (workspaceId, email, role = "viewer") =>
      request(`/v1/workspaces/${encodeURIComponent(workspaceId)}/invitations`, {
        method: "POST",
        body: JSON.stringify({ email, role }),
      }),
    acceptInvitation: (token) =>
      request("/v1/workspaces/invitations/accept", {
        method: "POST",
        body: JSON.stringify({ token }),
      }),
    getMfaStatus: () => request("/v1/auth/mfa/status"),
    enrollTotp: () => request("/v1/auth/mfa/totp/enroll", { method: "POST" }),
    confirmTotp: (code) =>
      request("/v1/auth/mfa/totp/confirm", {
        method: "POST",
        body: JSON.stringify({ code }),
      }),
    verifyTotp: (code, mfaChallengeToken = null) =>
      request("/v1/auth/mfa/totp/verify", {
        method: "POST",
        body: JSON.stringify({
          code,
          mfa_challenge_token: mfaChallengeToken || null,
        }),
      }),
    disableTotp: () => request("/v1/auth/mfa/totp", { method: "DELETE" }),
    listPasskeys: () => request("/v1/auth/passkeys"),
    deletePasskey: (id) =>
      request(`/v1/auth/passkeys/${encodeURIComponent(id)}`, {
        method: "DELETE",
      }),
    beginPasskeyRegistration: () =>
      request("/v1/auth/passkeys/register/options", { method: "POST" }),
    finishPasskeyRegistration: (challenge, credential, label = "Passkey") =>
      request("/v1/auth/passkeys/register/verify", {
        method: "POST",
        body: JSON.stringify({ challenge, credential, label }),
      }),
    beginPasskeyAuth: () =>
      request("/v1/auth/passkeys/authenticate/options", { method: "POST" }),
    finishPasskeyAuth: (challenge, credential, clientId = null) =>
      request("/v1/auth/passkeys/authenticate/verify", {
        method: "POST",
        body: JSON.stringify({ challenge, credential, client_id: clientId || null }),
      }),
  };
}
