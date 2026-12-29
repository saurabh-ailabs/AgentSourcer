"use client";

import { useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { BriefcaseIcon, CircleCheckIcon, CircleDashedIcon, CirclePauseIcon, CircleXIcon, FilePenIcon, MapPinIcon, PlusIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { placeLabel } from "@/components/location-fields";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";

type Job = Schemas["Job"];
type Status = Job["status"];
const FILTERS = ["all", "draft", "open", "on_hold", "closed"] as const;
type Filter = (typeof FILTERS)[number];
const matches = (f: Filter, s: Status) => f === "all" || f === s || (f === "closed" && s.startsWith("closed"));

export function JobStatusBadge({ status }: { status: Status }) {
  const t = useTranslations("jobs.status");
  const icon = { draft: FilePenIcon, open: CircleDashedIcon, on_hold: CirclePauseIcon, closed_filled: CircleCheckIcon, closed_cancelled: CircleXIcon }[status];
  return <StatusBadge icon={icon} label={t(status)} tone={status === "open" ? "info" : "muted"} />;
}

// Jobs as cards: title, status, where, openings and process. Also the process and event pages' Jobs tab.
// `action` adds a control to each card (the event page's Remove), drawn above the card's link.
export function JobList({ jobs, canCreate, filters = true, action }: { jobs: Job[]; canCreate: boolean; filters?: boolean; action?: (job: Job) => React.ReactNode }) {
  const t = useTranslations("jobs");
  const locale = useLocale();
  const [filter, setFilter] = useState<Filter>("all");
  const visible = jobs.filter((j) => matches(filter, j.status));
  const newButton = canCreate && (
    <Button asChild>
      <Link href="/jobs/new">
        <PlusIcon aria-hidden />
        {t("new")}
      </Link>
    </Button>
  );
  if (jobs.length === 0) return <EmptyState icon={BriefcaseIcon} title={t("emptyTitle")} body={t("emptyBody")} action={newButton} />;
  return (
    <section className="grid gap-4">
      {filters && (
        <div className="flex flex-wrap items-end justify-between gap-3">
          {/* Filters, not page tabs: buttons that say which one is on. */}
          <div role="group" aria-label={t("filter.label")} className="-mb-px flex max-w-full gap-5 overflow-x-auto border-b">
            {FILTERS.map((f) => (
              <button
                key={f}
                type="button"
                aria-pressed={filter === f}
                onClick={() => setFilter(f)}
                className="flex h-11 shrink-0 items-center gap-1.5 border-b-2 border-transparent text-sm text-muted-foreground transition-colors duration-(--duration-fast) ease-standard hover:text-foreground focus-visible:ring-3 focus-visible:ring-primary/15 focus-visible:outline-none aria-pressed:border-primary aria-pressed:font-medium aria-pressed:text-foreground"
              >
                {f === "all" || f === "closed" ? t(`filter.${f}`) : t(`status.${f}`)}
                <span className="rounded-sm bg-surface-subtle px-1.5 text-xs tabular-nums text-muted-foreground">{jobs.filter((j) => matches(f, j.status)).length}</span>
              </button>
            ))}
          </div>
          {newButton}
        </div>
      )}
      {visible.length === 0 && <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">{t("filter.empty")}</p>}
      <ul className="grid gap-3 md:grid-cols-2">
        {visible.map((j) => (
          <li key={j.id} className="relative flex flex-col gap-2 rounded-lg border bg-surface p-4 transition-colors duration-(--duration-fast) ease-standard hover:border-subtle-foreground">
            <div className="flex items-start justify-between gap-3">
              {/* The whole card opens the job. */}
              <Link href={`/jobs/${j.id}`} className="min-w-0 text-sm font-medium break-words after:absolute after:inset-0 after:rounded-lg focus-visible:outline-none focus-visible:after:ring-3 focus-visible:after:ring-primary/15">
                {j.title}
              </Link>
              <JobStatusBadge status={j.status} />
            </div>
            <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
              <MapPinIcon className="mt-px size-3.5 shrink-0" aria-hidden />
              <span className="break-words">
                {j.locations.length ? j.locations.map((p) => placeLabel(p, locale)).join(" · ") : t("noLocation")}
                {j.work_mode && ` · ${t(`workMode.${j.work_mode}`)}`}
              </span>
            </p>
            <p className="mt-auto flex flex-wrap gap-x-1.5 text-xs text-muted-foreground">
              <span>{t("openings", { count: j.openings })}</span>
              <span aria-hidden>·</span>
              <span className="break-words">{j.process.name}</span>
            </p>
            {action && <div className="relative z-1 -mb-1 flex justify-end">{action(j)}</div>}
          </li>
        ))}
      </ul>
    </section>
  );
}
