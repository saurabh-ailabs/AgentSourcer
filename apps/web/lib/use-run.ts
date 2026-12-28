"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";

type Result = { error?: unknown; response: Response };

// Runs one settings change, then refreshes the server data. Returns null on success, or the
// message to show: 409 details are short keys (self, name_taken, too_deep, in_use).
export function useRun() {
  const t = useTranslations("settings.errors");
  const router = useRouter();
  const [pending, setPending] = useState(false);

  async function run(call: () => Promise<Result>): Promise<string | null> {
    setPending(true);
    try {
      const { error, response } = await call();
      if (response.ok) {
        router.refresh();
        return null;
      }
      const key = response.status === 403 ? "forbidden" : (error as { detail?: unknown } | undefined)?.detail;
      return typeof key === "string" && t.has(key as "generic") ? t(key as "generic") : t("generic");
    } catch {
      return t("generic");
    } finally {
      setPending(false);
    }
  }

  return { run, pending };
}
