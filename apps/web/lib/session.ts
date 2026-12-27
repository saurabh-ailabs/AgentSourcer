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
