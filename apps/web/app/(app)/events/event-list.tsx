"use client";

import { useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { CalendarClockIcon, CalendarDaysIcon, CircleCheckIcon, CircleDotIcon, PlusIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { Cell, DataTable, FilterBar, matchesSearch, NoMatch, Row, RowLink } from "@/components/list-view";
import { placeLabel } from "@/components/location-fields";
import { PageHeader } from "@/components/page-header";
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
  const [search, setSearch] = useState("");
  const [creating, setCreating] = useState(false);
  const visible = events.filter((e) => (filter === "all" || e.status === filter) && matchesSearch(e.name, search));
  const newButton = canCreate && (
    <Button onClick={() => setCreating(true)}>
      <PlusIcon aria-hidden />
      {t("new")}
    </Button>
  );
  const places = (e: Event) => e.locations.map((p) => placeLabel(p, locale)).join(", ");
  return (
    <>
      <PageHeader title={t("title")} action={events.length > 0 && newButton} />
      {events.length > 0 && (
        <FilterBar
          label={t("filter.label")}
          options={FILTERS.map((f) => ({ key: f, label: f === "all" ? t("filter.all") : t(`status.${f}`), count: events.filter((e) => f === "all" || e.status === f).length }))}
          value={filter}
          onChange={setFilter}
          search={search}
          onSearch={setSearch}
          searchLabel={t("filter.search")}
        />
      )}
      <div className="p-4 md:p-5 xl:p-6">
        {events.length === 0 ? (
          <EmptyState icon={CalendarDaysIcon} title={t("emptyTitle")} body={t("emptyBody")} action={newButton} />
        ) : visible.length === 0 ? (
          <NoMatch>{t("filter.empty")}</NoMatch>
        ) : (
          <DataTable
            columns={[
              { label: t("col.event") },
              { label: t("col.status"), className: "w-px whitespace-nowrap" },
              { label: t("col.dates"), className: "hidden md:table-cell" },
              { label: t("col.location"), className: "hidden lg:table-cell" },
              { label: t("col.jobs"), className: "hidden md:table-cell w-28" },
            ]}
          >
            {visible.map((e) => (
              <Row key={e.id}>
                <Cell>
                  <RowLink href={`/events/${e.id}`}>{e.name}</RowLink>
                  <p className="text-xs text-muted-foreground break-words">
                    {t(`type.${e.type}`)}
                    <span className="md:hidden">
                      {[dateRange(e.start_date, e.end_date, locale), t("jobCount", { count: e.job_count })].filter(Boolean).map((part) => ` · ${part}`)}
                    </span>
                  </p>
                </Cell>
                <Cell>
                  <EventStatusBadge status={e.status} />
                </Cell>
                <Cell className="hidden md:table-cell">{dateRange(e.start_date, e.end_date, locale) ?? <span className="text-muted-foreground">{t("noDates")}</span>}</Cell>
                <Cell className="hidden lg:table-cell">{places(e) || <span className="text-muted-foreground">{t("noLocation")}</span>}</Cell>
                <Cell className="hidden text-muted-foreground md:table-cell">{t("jobCount", { count: e.job_count })}</Cell>
              </Row>
            ))}
          </DataTable>
        )}
      </div>
      {creating && <EventSheet event={null} lists={lists} onClose={() => setCreating(false)} />}
    </>
  );
}
