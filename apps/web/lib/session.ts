// Server-side: who is signed in, for layouts and pages. Calls the API directly with the browser's cookies.
import { cache } from "react";
import { cookies } from "next/headers";
import { createApiClient, type Schemas } from "api-client";

export type Me = Schemas["Me"];

export const getMe = cache(async (): Promise<Me | null> => {
  const jar = await cookies();
  if (!jar.has("session")) return null;
  const api = createApiClient({
    baseUrl: process.env.API_URL ?? "http://localhost:8000",
    headers: { cookie: jar.toString() },
  });
  const { data } = await api.GET("/me", { cache: "no-store" });
  return data ?? null;
});

export type InviteDetails = Schemas["InviteDetails"];

// What an invite is for (workspace, email); null if the link is used or expired. Server to server,
// so the double-submit CSRF pair is made here: CSRF guards browsers, not this call.
export async function getInvite(token: string): Promise<InviteDetails | null> {
  const csrf = crypto.randomUUID();
  const api = createApiClient({
    baseUrl: process.env.API_URL ?? "http://localhost:8000",
    headers: { cookie: `csrf=${csrf}`, "x-csrf-token": csrf },
  });
  const { data } = await api.POST("/auth/invite/details", { body: { token }, cache: "no-store" });
  return data ?? null;
}
