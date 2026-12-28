// Server-side: who is signed in, for layouts and pages. Calls the API directly with the browser's cookies.
import { cache } from "react";
import { cookies } from "next/headers";
import { createApiClient, type Schemas } from "api-client";

export type Me = Schemas["Me"];

// API client for server components, sending the browser's cookies.
export async function serverApi() {
  const jar = await cookies();
  return createApiClient({
    baseUrl: process.env.API_URL ?? "http://localhost:8000",
    headers: { cookie: jar.toString() },
  });
}

export const getMe = cache(async (): Promise<Me | null> => {
  if (!(await cookies()).has("session")) return null;
  const { data } = await (await serverApi()).GET("/me", { cache: "no-store" });
  return data ?? null;
});

export type InviteDetails = Schemas["InviteDetails"];

// Reads what a link is for, without using it up. Server to server, so the double-submit CSRF pair
// is made here: CSRF guards browsers, not this call.
function linkApi() {
  const csrf = crypto.randomUUID();
  return createApiClient({
    baseUrl: process.env.API_URL ?? "http://localhost:8000",
    headers: { cookie: `csrf=${csrf}`, "x-csrf-token": csrf },
  });
}

// Workspace and email of an invite; null if the link is used or expired.
export async function getInvite(token: string): Promise<InviteDetails | null> {
  const { data } = await linkApi().POST("/auth/invite/details", { body: { token }, cache: "no-store" });
  return data ?? null;
}

// Whose sign-in or reset link this is; null if the link is used or expired.
export async function getLinkEmail(token: string, purpose: "magic_link" | "password_reset") {
  const { data } = await linkApi().POST("/auth/link/email", { body: { token, purpose }, cache: "no-store" });
  return data?.email ?? null;
}

export function sameEmail(a: string, b: string) {
  return a.toLowerCase() === b.toLowerCase();
}
