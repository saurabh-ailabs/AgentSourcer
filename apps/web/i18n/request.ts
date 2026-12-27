import { getRequestConfig } from "next-intl/server";

// English only for now (CLAUDE.md); no locale in the URL.
export default getRequestConfig(async () => ({
  locale: "en",
  messages: (await import("../messages/en.json")).default,
}));
