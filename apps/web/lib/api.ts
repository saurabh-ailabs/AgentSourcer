// Browser client. Calls go through /api on this origin (next.config rewrites), so cookies are first-party.
import { createApiClient } from "api-client";

export const api = createApiClient({ baseUrl: "/api" });

function csrfCookie() {
  return document.cookie.match(/(?:^|; )csrf=([^;]*)/)?.[1];
}

// keepalive lets a request finish after the page unloads. Only for requests started in the next
// moment (undo.ts flushes pending deletes as the page goes away); keepalive bodies cap at 64 KB.
let keepaliveUntil = 0;
export function sendNextAsKeepalive() {
  keepaliveUntil = Date.now() + 1000;
}

// Double-submit CSRF: echo the csrf cookie in a header on every request that changes data.
api.use({
  async onRequest({ request }) {
    if (request.method === "GET") return;
    const keepalive = Date.now() < keepaliveUntil;
    if (!csrfCookie()) await fetch("/api/auth/csrf", { keepalive });
    request.headers.set("x-csrf-token", csrfCookie() ?? "");
    return keepalive ? new Request(request, { keepalive: true }) : request;
  },
});

// After the session changes (sign in, switch workspace, sign out), load the page fresh: no client
// cache from the old session survives, and the root layout re-renders the workspace's brand theme.
export function reloadTo(path: string) {
  window.location.assign(path);
}

export async function switchWorkspace(tenant_id: string) {
  const { response } = await api.POST("/me/workspace", { body: { tenant_id } });
  if (response.ok) reloadTo("/");
  return response.ok;
}

export async function signOut(to = "/sign-in") {
  await api.POST("/auth/logout");
  reloadTo(to);
}
