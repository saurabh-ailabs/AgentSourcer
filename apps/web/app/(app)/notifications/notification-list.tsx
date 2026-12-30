"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { BellIcon, CheckCheckIcon, SettingsIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { cn } from "cn";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

type Item = Schemas["Notification"] & { when: string };

// Where each notification leads.
function href(n: Item): string {
  switch (n.type) {
    case "run_finished":
      return `/jobs/${n.job_id}?tab=sourcing`;
    case "import_finished":
    case "sla_breached":
      return n.job_id ? `/jobs/${n.job_id}?tab=candidates` : "/candidates";
    case "quota_80":
    case "quota_100":
      return "/settings/ai";
    default:
      return n.candidate_id ? `/candidates/${n.candidate_id}` : n.job_id ? `/jobs/${n.job_id}` : "/";
  }
}

// The bell (PRD §5.7): newest first, unread marked by a dot and bold text, never colour alone.
export function NotificationList({ initial }: { initial: Item[] }) {
  const t = useTranslations("notifications");
  const router = useRouter();
  const [items, setItems] = useState(initial);
  const unread = items.some((n) => !n.read);

  function sentence(n: Item): string {
    const v = { job: n.job_title ?? t("aJob"), candidate: n.candidate_name ?? t("aCandidate"), actor: n.actor_name ?? t("someone"), stage: n.stage_name ?? "", count: n.count ?? 0 };
    if (n.type === "run_finished") return n.status === "failed" ? t("runFailed", v) : t("runFinished", v);
    if (n.type === "import_finished") return t(`upload.${n.kind === "resume" ? "resume" : "excel"}.${n.status === "failed" ? "failed" : n.status === "needs_review" ? "check" : "done"}`);
    return t(`types.${n.type}`, v);
  }

  async function markAll() {
    await api.POST("/notifications/read", { body: { all: true, ids: [] } });
    setItems(items.map((n) => ({ ...n, read: true })));
  }

  async function open(n: Item) {
    if (!n.read) void api.POST("/notifications/read", { body: { ids: [n.id], all: false } });
    router.push(href(n));
  }

  return (
    <>
      <PageHeader
        title={t("title")}
        action={
          <div className="flex items-center gap-2">
            {unread && (
              <Button variant="secondary" size="sm" onClick={() => void markAll()}>
                <CheckCheckIcon aria-hidden />
                {t("markAll")}
              </Button>
            )}
            <Button variant="ghost" size="icon" asChild>
              <Link href="/settings/notifications" aria-label={t("settings")}>
                <SettingsIcon aria-hidden />
              </Link>
            </Button>
          </div>
        }
      />
      <div className="mx-auto w-full max-w-3xl p-4 md:p-5 xl:p-6">
        {items.length === 0 ? (
          <EmptyState icon={BellIcon} title={t("emptyTitle")} body={t("emptyBody")} />
        ) : (
          <ul className="divide-y rounded-lg border bg-surface">
            {items.map((n) => (
              <li key={n.id}>
                <button type="button" onClick={() => void open(n)} className="flex min-h-11 w-full items-start gap-3 px-4 py-3 text-start hover:bg-surface-subtle">
                  <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", n.read ? "bg-transparent" : "bg-primary")} aria-hidden />
                  <span className="grid min-w-0 gap-0.5">
                    <span className={cn("text-sm break-words", !n.read && "font-medium")}>
                      {!n.read && <span className="sr-only">{t("unread")} </span>}
                      {sentence(n)}
                    </span>
                    <span className="text-xs text-muted-foreground">{n.when}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </>
  );
}
