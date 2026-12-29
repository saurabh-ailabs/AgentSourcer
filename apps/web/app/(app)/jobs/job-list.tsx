"use client";

import { useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { BriefcaseIcon, CircleCheckIcon, CircleDashedIcon, CirclePauseIcon, CircleXIcon, FilePenIcon, PlusIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { Cell, DataTable, FilterBar, matchesSearch, NoMatch, Row, RowLink } from "@/components/list-view";
import { placeLabel } from "@/components/location-fields";
import { PageHeader } from "@/components/page-header";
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

// Jobs as a table: title and process, status, where, openings, owner, last change. Also the
// process and event pages' Jobs tab (`page` off: no top bar, filters or owner column).
// `action` adds a control to each row (the event page's Remove), drawn above the row's link.
export function JobList({
  jobs,
  canCreate,
  page = false,
  members,
  action,
}: {
  jobs: Job[];
  canCreate: boolean;
  page?: boolean;
  members?: Schemas["Member"][];
  action?: (job: Job) => React.ReactNode;
}) {
  const t = useTranslations("jobs");
  const c = useTranslations("common");
  const locale = useLocale();
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const visible = jobs.filter((j) => matches(filter, j.status) && matchesSearch(j.title, search));
  const owner = (id: string) => members?.find((m) => m.user_id === id)?.full_name;
  const day = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" });
  const where = (j: Job) =>
    [j.locations.length ? j.locations.map((p) => placeLabel(p, locale)).join(" · ") : t("noLocation"), j.work_mode && t(`workMode.${j.work_mode}`)].filter(Boolean).join(" · ");
  const newButton = canCreate && (
    <Button asChild>
      <Link href="/jobs/new">
        <PlusIcon aria-hidden />
        {t("new")}
      </Link>
    </Button>
  );
  const columns = [
    { label: t("col.job") },
    { label: t("col.status"), className: "w-px whitespace-nowrap" },
    { label: t("col.location"), className: "hidden md:table-cell" },
    { label: t("col.openings"), className: "hidden lg:table-cell w-24" },
    ...(members ? [{ label: t("col.owner"), className: "hidden lg:table-cell" }] : []),
    { label: t("col.updated"), className: "hidden xl:table-cell w-32" },
    ...(action ? [{ label: c("actionsColumn"), className: "w-px sr-only" }] : []),
  ];
  const body =
    jobs.length === 0 ? (
      <EmptyState icon={BriefcaseIcon} title={t("emptyTitle")} body={t("emptyBody")} action={newButton} />
    ) : visible.length === 0 ? (
      <NoMatch>{t("filter.empty")}</NoMatch>
    ) : (
      <DataTable columns={columns}>
        {visible.map((j) => (
          <Row key={j.id}>
            <Cell>
              <RowLink href={`/jobs/${j.id}`}>{j.title}</RowLink>
              <p className="text-xs text-muted-foreground break-words">
                {j.process.name}
                <span className="md:hidden"> · {where(j)}</span>
              </p>
            </Cell>
            <Cell>
              <JobStatusBadge status={j.status} />
            </Cell>
            <Cell className="hidden md:table-cell">{where(j)}</Cell>
            <Cell className="hidden tabular-nums lg:table-cell">{j.openings}</Cell>
            {members && <Cell className="hidden lg:table-cell">{owner(j.owner_id)}</Cell>}
            <Cell className="hidden text-muted-foreground xl:table-cell">{day.format(new Date(j.updated_at))}</Cell>
            {action && <Cell className="relative z-1">{action(j)}</Cell>}
          </Row>
        ))}
      </DataTable>
    );
  if (!page) return body;
  return (
    <>
      <PageHeader title={t("title")} action={jobs.length > 0 && newButton} />
      {jobs.length > 0 && (
        <FilterBar
          label={t("filter.label")}
          options={FILTERS.map((f) => ({ key: f, label: f === "all" || f === "closed" ? t(`filter.${f}`) : t(`status.${f}`), count: jobs.filter((j) => matches(f, j.status)).length }))}
          value={filter}
          onChange={setFilter}
          search={search}
          onSearch={setSearch}
          searchLabel={t("filter.search")}
        />
      )}
      <div className="p-4 md:p-5 xl:p-6">{body}</div>
    </>
  );
}
