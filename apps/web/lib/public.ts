// Server-side client for public pages (careers): no cookies, nobody is signed in.
import { createApiClient } from "api-client";

export function publicApi() {
  return createApiClient({ baseUrl: process.env.API_URL ?? "http://localhost:8000" });
}
