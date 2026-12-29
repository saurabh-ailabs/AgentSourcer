"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { BriefcaseIcon, ChartColumnIcon, PencilIcon, PlusIcon, UsersIcon, XIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { placeLabel } from "@/components/location-fields";
import { PageHeader } from "@/components/page-header";
import { SearchBox } from "@/components/search-picker";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { withUndo } from "@/lib/undo";
import { useUrlTab } from "@/lib/use-url-tab";
import { ImportPanel } from "../candidates/import-panel";
import { JobList } from "../jobs/job-list";
import { dateRange, EventStatusBadge } from "./event-list";
import { EventSheet, type EventLists } from "./event-sheet";

type Event = Schemas["Event"];
type Job = Schemas["Job"];
export type EventHistoryItem = Schemas["EventHistoryEntry"] & { when: string }; // formatted on the server
const TABS = ["jobs", "candidates", "dashboard", "activity"] as const;
type Tab = (typeof TABS)[number];

export function EventView({ event: initial, history, jobs: initialJobs, allJobs, lists, canCreateJobs, canImport, tab: startTab }: { event: Event; history: EventHistoryItem[]; jobs: Job[]; allJobs: Job[]; lists: EventLists; canCreateJobs: boolean; canImport: boolean; tab?: string | string[] }) {
  const t = useTranslations("events");
  const v = useTranslations("events.view");
  const c = useTranslations("common");
  const js = useTranslations("jobs.status");
  const locale = useLocale();
  const router = useRouter();
  const [event, setEvent] = useState(initial);
  const [jobs, setJobs] = useState(initialJobs);
  const [editing, setEditing] = useState(false);
  const [tab, setTab] = useUrlTab<Tab>(TABS, startTab);
  const path = { params: { path: { event_id: event.id } } };

  const person = lists.members.find((m) => m.user_id === event.owner_id)?.full_name;
  const units = event.bu_ids.map((id) => lists.units.find((u) => u.id === id)?.name).filter(Boolean).join(", ");
  const cities = event.locations.map((p) => placeLabel(p, locale)).join(", ");

  async function add(id: string) {
    const job = allJobs.find((j) => j.id === id);
    if (!job) return;
    const res = await api.POST("/events/{event_id}/jobs", { ...path, body: { job_id: id } });
    if (!res.response.ok) return toast.error(v("addFailed"));
    setJobs((js) => [...js, job]);
    toast.success(v("added", { title: job.title }));
    router.refresh();
  }

  function remove(job: Job) {
    const before = jobs;
    setJobs((js) => js.filter((j) => j.id !== job.id));
    withUndo({
      message: v("removed", { title: job.title }),
      undoLabel: c("undo"),
      undo: () => setJobs(before),
      commit: async () => {
        const res = await api.DELETE("/events/{event_id}/jobs/{job_id}", { params: { path: { event_id: event.id, job_id: job.id } } });
        if (!res.response.ok) {
          setJobs(before);
          toast.error(v("removeFailed"));
        } else router.refresh();
      },
    });
  }

  const inEvent = new Set(jobs.map((j) => j.id));
  const searchJobs = (q: string) =>
    allJobs
      .filter((j) => !inEvent.has(j.id) && j.title.toLowerCase().includes(q.toLowerCase()))
      .slice(0, 8)
      .map((j) => ({ id: j.id, label: j.title, detail: js(j.status) }));

  const actions = (
    <>
      {event.can_edit && (
        <Button variant="secondary" onClick={() => setEditing(true)}>
          <PencilIcon aria-hidden />
          {v("edit")}
        </Button>
      )}
      {event.can_edit && canCreateJobs && (
        <Button asChild>
          <Link href={`/jobs/new?event_id=${event.id}`}>
            <PlusIcon aria-hidden />
            {v("newJob")}
          </Link>
        </Button>
      )}
    </>
  );

  return (
    <>
      <PageHeader title={event.name} parent={{ href: "/events", label: t("title") }} action={<div className="hidden items-center gap-2 sm:flex">{actions}</div>} />
      <div className="border-b bg-surface">
        <div className="mx-auto grid w-full max-w-6xl gap-3 px-4 pt-3 md:px-5 xl:px-6">
          <p className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-sm text-muted-foreground">
            <EventStatusBadge status={event.status} />
            {[t(`type.${event.type}`), dateRange(event.start_date, event.end_date, locale), cities, units, person && v("owner", { name: person })].filter(Boolean).map((part, i) => (
              <span key={i} className="inline-flex items-center gap-1.5 break-words">
                <span aria-hidden>·</span>
                {part}
              </span>
            ))}
          </p>
          {event.description && <p className="max-w-3xl text-sm break-words whitespace-pre-line">{event.description}</p>}
          {actions && <div className="flex gap-2 sm:hidden [&>*]:flex-1">{actions}</div>}
          <div role="tablist" aria-label={t("tabs.label")} className="-mb-px flex gap-6 overflow-x-auto [scrollbar-width:none]">
            {TABS.map((key) => (
              <button
                key={key}
                type="button"
                role="tab"
                id={`tab-${key}`}
                aria-selected={tab === key}
                aria-controls={`panel-${key}`}
                onClick={() => setTab(key)}
                className="flex h-11 shrink-0 items-center gap-1.5 border-b-2 border-transparent text-sm text-muted-foreground transition-colors duration-(--duration-fast) ease-standard hover:text-foreground focus-visible:-outline-offset-2 aria-selected:border-primary aria-selected:font-medium aria-selected:text-foreground"
              >
                {t(`tabs.${key}`)}
                {key === "jobs" && <span className="rounded-sm bg-surface-subtle px-1.5 text-xs tabular-nums text-muted-foreground">{jobs.length}</span>}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="mx-auto grid w-full max-w-6xl gap-4 p-4 md:p-5 xl:p-6">
        {tab === "jobs" && (
          <>
            {event.can_edit && (
              <div className="grid max-w-md gap-1.5">
                <label htmlFor="event-add-job" className="text-sm font-medium">
                  {v("addJob")}
                </label>
                <SearchBox id="event-add-job" placeholder={v("addJobPlaceholder")} search={searchJobs} onPick={(o) => void add(o.id)} />
              </div>
            )}
            {jobs.length === 0 ? (
              <EmptyState icon={BriefcaseIcon} title={v("noJobsTitle")} body={v("noJobsBody")} />
            ) : (
              <JobList
                jobs={jobs}
                canCreate={false}
                action={
                  event.can_edit
                    ? (j) => (
                        <Button variant="ghost" size="sm" onClick={() => remove(j)} aria-label={v("removeLabel", { title: j.title })}>
                          <XIcon aria-hidden />
                          {v("remove")}
                        </Button>
                      )
                    : undefined
                }
              />
            )}
          </>
        )}
        {tab === "candidates" && (
          <>
            {/* shortcut: the combined candidate list across the event's jobs comes later; import works now. */}
            {canImport && jobs.some((j) => !j.status.startsWith("closed")) && (
              <ImportPanel target={{ kind: "event", eventId: event.id, jobs: jobs.filter((j) => !j.status.startsWith("closed")) }} onAdded={() => router.refresh()} />
            )}
            <EmptyState icon={UsersIcon} title={v("candidatesTitle")} body={v("candidatesBody")} />
          </>
        )}
        {tab === "dashboard" && <EmptyState icon={ChartColumnIcon} title={v("dashboardTitle")} body={v("dashboardBody")} />}
        {tab === "activity" && <Activity items={history} />}
      </div>
      {editing && (
        <EventSheet
          event={event}
          lists={lists}
          onClose={(saved) => {
            if (saved) setEvent(saved);
            setEditing(false);
          }}
        />
      )}
    </>
  );
}

function Activity({ items }: { items: EventHistoryItem[] }) {
  const h = useTranslations("events.history");
  if (items.length === 0) return <p className="text-sm text-muted-foreground">{h("empty")}</p>;
  return (
    <ol className="grid gap-0">
      {items.map((ev, i) => (
        <li key={i} className="relative grid gap-1 border-s ps-5 pb-5 last:pb-0">
          <span aria-hidden className="absolute -start-1.5 top-1 size-3 rounded-full border-2 border-background bg-border" />
          <p className="text-sm font-medium">{h(ev.action, { actor: ev.actor_name || h("someone"), title: ev.job_title || h("aJob") })}</p>
          <time className="text-xs text-muted-foreground" dateTime={ev.at}>
            {ev.when}
          </time>
          {ev.fields.length > 0 && (
            <ul className="mt-1 grid gap-0.5 text-sm text-muted-foreground">
              {ev.fields.map((field) => (
                <li key={field}>{h(`field.${field}`)}</li>
              ))}
            </ul>
          )}
        </li>
      ))}
    </ol>
  );
}
