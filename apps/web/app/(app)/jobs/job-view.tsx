"use client";

import { useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { CalendarDaysIcon, ChartColumnIcon, ChevronDownIcon, PencilIcon, SparklesIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { cn } from "cn";
import { EmptyState } from "@/components/empty-state";
import { placeLabel } from "@/components/location-fields";
import { PageHeader } from "@/components/page-header";
import { SearchBox } from "@/components/search-picker";
import { StageChip, type StageColor } from "@/components/stage-chip";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { useUrlTab } from "@/lib/use-url-tab";
import { JobCandidates } from "./job-candidates";
import { JobCareers } from "./job-careers";
import { JobForm } from "./job-form";
import { JobSourcing } from "./job-sourcing";
import { JobStatusBadge } from "./job-list";

type Job = Schemas["Job"];
export type JobHistoryItem = Schemas["JobHistoryEntry"] & { when: string }; // formatted on the server
type Lists = Omit<React.ComponentProps<typeof JobForm>, "job" | "onCancel" | "onDone">;
const TABS = ["overview", "candidates", "sourcing", "dashboard", "activity"] as const;
type Tab = (typeof TABS)[number];

// Full class names, so Tailwind finds them.
const DOT: Record<StageColor, string> = {
  slate: "bg-stage-slate",
  indigo: "bg-stage-indigo",
  teal: "bg-stage-teal",
  sky: "bg-stage-sky",
  violet: "bg-stage-violet",
  pink: "bg-stage-pink",
  orange: "bg-stage-orange",
  lime: "bg-stage-lime",
};

// The job page: read by default, Edit swaps in the form (Figma "Job · view" / "Job · edit").
export function JobView({ job: initial, history, updated, events, candidates, canMove, canExplain, tab: startTab, view: startView, ...lists }: Lists & { job: Job; history: JobHistoryItem[]; updated: string; events: Schemas["Event"][]; candidates: Schemas["JobCandidate"][] | null; canMove: boolean; canExplain: boolean; tab?: string | string[]; view?: string | string[] }) {
  const t = useTranslations("jobs");
  const v = useTranslations("jobs.view");
  const locale = useLocale();
  const [job, setJob] = useState(initial);
  const [editing, setEditing] = useState(false);
  // The old Pipeline tab is the Candidates tab's board now; its links still land there.
  const [tab, setTab] = useUrlTab<Tab>(TABS, startTab === "pipeline" ? "candidates" : startTab);
  const [view, setViewState] = useState<"table" | "board">(startTab === "pipeline" || startView === "board" ? "board" : "table");
  const setView = (v: "table" | "board") => {
    setViewState(v);
    const url = new URL(window.location.href);
    if (v === "board") url.searchParams.set("view", "board");
    else url.searchParams.delete("view");
    window.history.replaceState(window.history.state, "", url);
  };
  const [entries, setEntries] = useState(candidates);
  const [runOpen, setRunOpen] = useState(false);
  const reloadEntries = async () => {
    const { data } = await api.GET("/jobs/{job_id}/candidates", { params: { path: { job_id: job.id } } });
    if (data) setEntries(data);
  };
  const updateEntries = (fn: (e: Schemas["JobCandidate"][]) => Schemas["JobCandidate"][]) => setEntries((e) => (e ? fn(e) : e));

  if (editing)
    return (
      <JobForm
        job={job}
        {...lists}
        onCancel={() => setEditing(false)}
        onDone={(saved) => {
          setJob(saved);
          setEditing(false);
        }}
      />
    );

  const unit = lists.units.find((u) => u.id === job.bu_id)?.name;
  const team = lists.teams.find((x) => x.id === job.team_id)?.name;
  const person = (id: string) => lists.members.find((m) => m.user_id === id)?.full_name || v("someone");
  const cities = job.locations.map((p) => placeLabel(p, locale)).join(", ");
  const stages = job.process.stages.filter((s) => s.type !== "rejected");
  const money = (n: number) => new Intl.NumberFormat(locale, { style: "currency", currency: job.salary_currency ?? "INR", maximumFractionDigits: 0 }).format(n);
  const salary =
    job.salary_min !== null && job.salary_max !== null
      ? `${money(job.salary_min)} – ${money(job.salary_max)}`
      : job.salary_min !== null
        ? v("from", { amount: money(job.salary_min) })
        : job.salary_max !== null
          ? v("upTo", { amount: money(job.salary_max) })
          : null;
  const experience = job.exp_min !== null && job.exp_max !== null ? v("years", { min: job.exp_min, max: job.exp_max }) : null;
  const none = <span className="text-subtle-foreground">{v("none")}</span>;
  // Events this job can join: ones I can edit that don't have it yet.
  const searchEvents = (q: string) =>
    events
      .filter((x) => x.can_edit && !job.events.some((je) => je.id === x.id) && x.name.toLowerCase().includes(q.toLowerCase()))
      .slice(0, 8)
      .map((x) => ({ id: x.id, label: x.name }));
  async function joinEvent(id: string, name: string) {
    const res = await api.POST("/events/{event_id}/jobs", { params: { path: { event_id: id } }, body: { job_id: job.id } });
    if (!res.response.ok) return toast.error(v("eventFailed"));
    setJob({ ...job, events: [...job.events, { id, name }] });
    toast.success(v("eventAdded", { name }));
  }
  const actions = (
    <>
      {job.can_edit && (
        <Button variant="secondary" onClick={() => setEditing(true)}>
          <PencilIcon aria-hidden />
          {v("edit")}
        </Button>
      )}
      <Button
        variant="ai"
        onClick={() => {
          setTab("sourcing");
          setRunOpen(true);
        }}
      >
        <SparklesIcon aria-hidden />
        {v("source")}
      </Button>
    </>
  );

  return (
    <>
      <PageHeader title={job.title} parent={{ href: "/jobs", label: t("title") }} action={<div className="hidden items-center gap-2 sm:flex">{actions}</div>} />
      <div className="border-b bg-surface">
        <div className="mx-auto grid w-full max-w-6xl gap-3 px-4 pt-3 md:px-5 xl:px-6">
          <p className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-sm text-muted-foreground">
            <JobStatusBadge status={job.status} />
            {[unit, team, cities, job.work_mode && t(`workMode.${job.work_mode}`), v("updated", { when: updated })].filter(Boolean).map((part, i) => (
              <span key={i} className="inline-flex items-center gap-1.5 break-words">
                <span aria-hidden>·</span>
                {part}
              </span>
            ))}
          </p>
          <div className="flex gap-2 sm:hidden [&>*:last-child]:flex-1">{actions}</div>
          <ol aria-label={v("pipeline")} className="flex gap-2 overflow-x-auto [scrollbar-width:none] sm:gap-0 sm:divide-x">
            {stages.map((s) => (
              <li key={s.id} className="grid w-28 shrink-0 gap-0.5 rounded-md bg-surface-subtle px-3 py-2 sm:w-auto sm:min-w-0 sm:flex-1 sm:shrink sm:rounded-none sm:bg-transparent sm:py-1 sm:first:ps-0">
                <span className="flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
                  <span aria-hidden className={cn("size-2 shrink-0 rounded-full", DOT[s.color])} />
                  <span className="truncate">{s.name}</span>
                </span>
                <span className="text-lg font-semibold tabular-nums">{entries ? entries.filter((e) => e.stage_id === s.id).length : "–"}</span>
              </li>
            ))}
          </ol>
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
                className="flex h-11 shrink-0 items-center border-b-2 border-transparent text-sm text-muted-foreground transition-colors duration-(--duration-fast) ease-standard hover:text-foreground focus-visible:-outline-offset-2 aria-selected:border-primary aria-selected:font-medium aria-selected:text-foreground"
              >
                {t(`tabs.${key}`)}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="mx-auto w-full max-w-6xl p-4 md:p-5 xl:p-6">
        {tab === "overview" && (
          <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
            {/* One card with dividers on wider screens; separate folding cards on phones. */}
            <div className="grid min-w-0 gap-3 md:gap-0 md:divide-y md:rounded-lg md:border md:bg-surface md:px-5">
              <Fold block title={v("description")} open>
                <Description text={job.description} />
              </Fold>
              <Fold block title={v("skills")} summary={[...job.must_skills, ...job.nice_skills].map((s) => s.label).join(", ")}>
                <Tags label={t("fields.must")} items={job.must_skills.map((s) => s.label)} none={none} />
                <Tags label={t("fields.nice")} items={job.nice_skills.map((s) => s.label)} none={none} />
              </Fold>
              <Fold block title={t("sections.qualifications")} summary={[...job.education, ...job.certifications].join(", ")}>
                <Tags label={t("fields.education")} items={job.education} none={none} />
                <Tags label={t("fields.certifications")} items={job.certifications} none={none} />
              </Fold>
              <Fold block title={t("sections.notes")} summary={job.additional_instructions ?? ""}>
                <p className="text-sm break-words whitespace-pre-line">{job.additional_instructions || none}</p>
              </Fold>
            </div>
            <div className="grid min-w-0 gap-3">
              <Fold title={v("details")} summary={[t("openings", { count: job.openings }), experience, job.target_date].filter(Boolean).join(" · ")}>
                <Facts
                  rows={[
                    [t("fields.status"), t(`status.${job.status}`)],
                    [t("fields.openings"), String(job.openings)],
                    [v("experience"), experience ?? none],
                    [t("fields.workMode"), job.work_mode ? t(`workMode.${job.work_mode}`) : none],
                    [t("fields.locations"), cities || none],
                    [t("fields.target"), job.target_date ?? none],
                  ]}
                />
              </Fold>
              <Fold title={t("sections.team")} summary={[unit, team, person(job.owner_id)].filter(Boolean).join(" · ")}>
                <Facts
                  rows={[
                    [t("fields.bu"), unit ?? none],
                    [t("fields.team"), team ?? none],
                    [t("fields.owner"), person(job.owner_id)],
                    [t("fields.managers"), job.hiring_manager_ids.map(person).join(", ") || none],
                  ]}
                />
              </Fold>
              <Fold title={t("sections.process")} summary={`${job.process.name} · ${t("fields.processVersion", { version: job.process.version })}`}>
                <Facts
                  rows={[
                    [t("fields.process"), job.process.name],
                    [v("version"), job.process.version === job.process.latest_version ? v("latest", { version: job.process.version }) : v("older", { version: job.process.version, latest: job.process.latest_version })],
                  ]}
                />
                <ol className="flex flex-wrap gap-1" aria-label={job.process.name}>
                  {job.process.stages.map((s) => (
                    <li key={s.id}>
                      <StageChip name={s.name} color={s.color} />
                    </li>
                  ))}
                </ol>
              </Fold>
              <Fold title={v("events")} summary={job.events.map((x) => x.name).join(", ")}>
                {job.events.length ? (
                  <ul className="flex flex-wrap gap-1.5">
                    {job.events.map((x) => (
                      <li key={x.id}>
                        <Link href={`/events/${x.id}`} className="inline-flex min-h-11 items-center gap-1.5 rounded-md border bg-surface-subtle px-2 text-sm break-words hover:border-subtle-foreground md:min-h-8">
                          <CalendarDaysIcon className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />
                          {x.name}
                        </Link>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm">{none}</p>
                )}
                {events.some((x) => x.can_edit) && (
                  <div className="grid gap-1.5">
                    <label htmlFor="job-add-event" className="text-sm text-muted-foreground">
                      {v("addEvent")}
                    </label>
                    <SearchBox id="job-add-event" placeholder={v("addEventPlaceholder")} search={searchEvents} onPick={(o) => void joinEvent(o.id, o.label)} />
                  </div>
                )}
              </Fold>
              {candidates !== null && (
                <Fold title={v("careers")}>
                  <JobCareers jobId={job.id} canEdit={job.can_edit} />
                </Fold>
              )}
              {job.salary_visible && (
                <Fold title={t("sections.pay")} summary={salary ?? ""}>
                  <Facts rows={[[v("range"), salary ?? none]]} />
                  <p className="text-xs text-muted-foreground">{t("fields.salaryHint")}</p>
                </Fold>
              )}
            </div>
          </div>
        )}
        {tab === "candidates" && <JobCandidates job={job} entries={entries} setEntries={updateEntries} canMove={canMove} canExplain={canExplain} view={view} setView={setView} />}
        {tab === "sourcing" && <JobSourcing jobId={job.id} runOpen={runOpen} setRunOpen={setRunOpen} onAccepted={() => void reloadEntries()} />}
        {tab === "dashboard" && <EmptyState icon={ChartColumnIcon} title={v("dashboardTitle")} body={v("dashboardBody")} />}
        {tab === "activity" && <Activity items={history} />}
      </div>
    </>
  );
}

// A section that folds shut on phones (with a one-line summary) and is always open from md up.
function Fold({ title, summary, open: startOpen = false, block, children }: { title: string; summary?: string; open?: boolean; block?: boolean; children: React.ReactNode }) {
  const [open, setOpen] = useState(startOpen);
  return (
    <section className={cn("grid gap-3 rounded-lg border bg-surface p-4", block && "md:rounded-none md:border-0 md:bg-transparent md:px-0 md:py-4")}>
      <h2 className="text-sm font-medium md:text-xs md:tracking-wide md:text-subtle-foreground md:uppercase">
        <span className="hidden md:inline">{title}</span>
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="-m-1 flex min-h-11 w-[calc(100%+0.5rem)] items-center justify-between gap-3 rounded-md p-1 text-start md:hidden">
          <span className="grid min-w-0 gap-0.5">
            {title}
            {!open && summary && <span className="text-sm font-normal break-words text-muted-foreground">{summary}</span>}
          </span>
          <ChevronDownIcon aria-hidden className={cn("size-4 shrink-0 text-subtle-foreground transition-transform duration-(--duration-fast)", open && "rotate-180")} />
        </button>
      </h2>
      <div className={cn("gap-3", open ? "grid" : "hidden md:grid")}>{children}</div>
    </section>
  );
}

function Description({ text }: { text: string | null }) {
  const v = useTranslations("jobs.view");
  const [full, setFull] = useState(false);
  if (!text) return <p className="text-sm text-subtle-foreground">{v("none")}</p>;
  const long = text.length > 400;
  return (
    <div className="grid justify-items-start gap-2">
      <p className={cn("text-sm break-words whitespace-pre-line", long && !full && "line-clamp-4")}>{text}</p>
      {long && (
        <button type="button" onClick={() => setFull(!full)} className="min-h-11 text-sm font-medium text-primary-text hover:underline md:min-h-0">
          {full ? v("less") : v("more")}
        </button>
      )}
    </div>
  );
}

function Tags({ label, items, none }: { label: string; items: string[]; none: React.ReactNode }) {
  return (
    <div className="grid gap-1.5 sm:grid-cols-[8rem_minmax(0,1fr)] sm:gap-3">
      <span className="text-sm text-muted-foreground">{label}</span>
      {items.length ? (
        <ul className="flex flex-wrap gap-1.5">
          {items.map((x) => (
            <li key={x} className="rounded-md border bg-surface-subtle px-2 py-0.5 text-sm break-words">
              {x}
            </li>
          ))}
        </ul>
      ) : (
        <span className="text-sm">{none}</span>
      )}
    </div>
  );
}

function Facts({ rows }: { rows: [string, React.ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-3 gap-y-2 text-sm">
      {rows.map(([k, val]) => (
        <div key={k} className="contents">
          <dt className="text-muted-foreground">{k}</dt>
          <dd className="break-words">{val}</dd>
        </div>
      ))}
    </dl>
  );
}

function Activity({ items }: { items: JobHistoryItem[] }) {
  const t = useTranslations("jobs");
  const h = useTranslations("jobs.history");
  if (items.length === 0) return <p className="text-sm text-muted-foreground">{h("empty")}</p>;
  return (
    <ol className="grid gap-0">
      {items.map((ev, i) => (
        <li key={i} className="relative grid gap-1 border-s ps-5 pb-5 last:pb-0">
          <span aria-hidden className="absolute -start-1.5 top-1 size-3 rounded-full border-2 border-background bg-border" />
          <p className="text-sm font-medium">{h(ev.action, { actor: ev.actor_name || h("someone") })}</p>
          <time className="text-xs text-muted-foreground" dateTime={ev.at}>
            {ev.when}
          </time>
          {ev.fields.length > 0 && (
            <ul className="mt-1 grid gap-0.5 text-sm text-muted-foreground">
              {ev.fields.map((field) => (
                <li key={field}>{field === "status" && ev.status ? h("statusTo", { status: t(`status.${ev.status}`) }) : h(`field.${field}`)}</li>
              ))}
            </ul>
          )}
        </li>
      ))}
    </ol>
  );
}
