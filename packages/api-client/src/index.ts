// Typed client for the API. Types come from the API's OpenAPI schema:
// run `pnpm --filter api-client generate` after changing an API route or schema.
import createClient, { type ClientOptions } from "openapi-fetch";

import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

export function createApiClient(options: ClientOptions) {
  return createClient<paths>(options);
}
