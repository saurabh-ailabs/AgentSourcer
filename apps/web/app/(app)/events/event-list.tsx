"use client";

import { useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { CalendarClockIcon, CalendarDaysIcon, CircleCheckIcon, CircleDotIcon, PlusIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { placeLabel } from "@/components/location-fields";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { EventSheet, type EventLists } from "./event-sheet";

type Event = Schemas["Event"];
const FILTERS = ["all", "planned", "active", "closed"] as const;

export function EventStatusBadge({ status }: { status: Event["status"] }) {
  const t = useTranslations("events.status");
  const icon = { planned: CalendarClockIcon, active: CircleDotIcon, closed: CircleCheckIcon }[status];
  return <StatusBadge icon={icon} label={t(status)} tone={status === "active" ? "info" : "muted"} />;
}

// "Mar 12, 2027 – Mar 14, 2027" from plain dates; read as UTC so no timezone shifts the day.
// Not Intl formatRange: Node and browsers put different invisible spaces around its dash, so the
// server's HTML and the browser's render disagree (a hydration error).
export function dateRange(start: string | null, end: string | null, locale: string) {
  const fmt = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" });
  const days = [start, end].filter((d): d is string => !!d);
  return days.length ? [...new Set(days)].map((d) => fmt.format(new Date(d))).join(" – ") : null;
}

export function EventList({ events, canCreate, lists }: { events: Event[]; canCreate: boolean; lists: EventLists }) {
  const t = useTranslations("events");
  const locale = useLocale();
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("all");
  const [creating, setCreating] = useState(false);
  const visible = events.filter((e) => filter === "all" || e.status === filter);
  const newButton = canCreate && (
    <Button onClick={() => setCreating(true)}>
      <PlusIcon aria-hidden />
      {t("new")}
    </Button>
  );
  return (
    <section className="grid gap-4">
      {events.length === 0 ? (
        <EmptyState icon={CalendarDaysIcon} title={t("emptyTitle")} body={t("emptyBody")} action={newButton} />
      ) : (
        <>
          <div className="flex flex-wrap items-end justify-between gap-3">
            {/* Filters, not page tabs: buttons that say which one is on. */}
            <div role="group" aria-label={t("filter.label")} className="-mb-px flex max-w-full gap-5 overflow-x-auto border-b [scrollbar-width:none]">
              {FILTERS.map((f) => (
                <button
                  key={f}
                  type="button"
                  aria-pressed={filter === f}
                  onClick={() => setFilter(f)}
                  className="flex h-11 shrink-0 items-center gap-1.5 border-b-2 border-transparent text-sm text-muted-foreground transition-colors duration-(--duration-fast) ease-standard hover:text-foreground focus-visible:-outline-offset-2 aria-pressed:border-primary aria-pressed:font-medium aria-pressed:text-foreground"
                >
                  {f === "all" ? t("filter.all") : t(`status.${f}`)}
                  <span className="rounded-sm bg-surface-subtle px-1.5 text-xs tabular-nums text-muted-foreground">{events.filter((e) => f === "all" || e.status === f).length}</span>
                </button>
              ))}
            </div>
            {newButton}
          </div>
          {visible.length === 0 && <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">{t("filter.empty")}</p>}
          <ul className="grid gap-3 md:grid-cols-2">
            {visible.map((e) => (
              <li key={e.id} className="relative flex flex-col gap-2 rounded-lg border bg-surface p-4 transition-colors duration-(--duration-fast) ease-standard hover:border-subtle-foreground">
                <div className="flex items-start justify-between gap-3">
                  {/* The whole card opens the event. */}
                  <Link href={`/events/${e.id}`} className="min-w-0 text-sm font-medium break-words after:absolute after:inset-0 after:rounded-lg focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:outline-offset-2 focus-visible:after:outline-ring">
                    {e.name}
                  </Link>
                  <EventStatusBadge status={e.status} />
                </div>
                <p className="flex flex-wrap gap-x-1.5 text-xs text-muted-foreground">
                  {[t(`type.${e.type}`), dateRange(e.start_date, e.end_date, locale), e.locations.map((p) => placeLabel(p, locale)).join(", ")].filter(Boolean).map((part, i) => (
                    <span key={i} className="break-words">
                      {i > 0 && <span aria-hidden>· </span>}
                      {part}
                    </span>
                  ))}
                </p>
                <p className="mt-auto text-xs text-muted-foreground">{t("jobCount", { count: e.job_count })}</p>
              </li>
            ))}
          </ul>
        </>
      )}
      {creating && <EventSheet event={null} lists={lists} onClose={() => setCreating(false)} />}
    </section>
  );
}
