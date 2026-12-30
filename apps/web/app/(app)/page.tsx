import Link from "next/link";
import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { AlertTriangleIcon, BriefcaseIcon, ClockIcon, PlusIcon, SearchIcon, UploadIcon } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import { PageHeader } from "@/components/page-header";
import { getMe, serverApi } from "@/lib/session";
import { JobStatusBadge } from "./jobs/job-list";

// Home, "My work" (PRD §11.5): what needs me today, then my jobs, runs and events.
export default async function HomePage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const t = await getTranslations("home");
  const { data } = await (await serverApi()).GET("/home", { cache: "no-store" });
  const tz = me.profile?.timezone ?? undefined;
  const when = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short", timeZone: tz });
  const day = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeZone: "UTC" });
  const first = data?.jobs.find((j) => j.status === "open");

  const actions = (
    <div className="flex flex-wrap gap-2">
      {data?.can_create_job && (
        <Link href="/jobs/new" className={buttonVariants()}>
          <PlusIcon aria-hidden />
          {t("newJob")}
        </Link>
      )}
      {first && (
        <>
          <Link href={`/jobs/${first.id}?tab=sourcing`} className={buttonVariants({ variant: "secondary" })}>
            <SearchIcon aria-hidden />
            {t("source", { job: first.title })}
          </Link>
          <Link href={`/jobs/${first.id}?tab=candidates`} className={buttonVariants({ variant: "secondary" })}>
            <UploadIcon aria-hidden />
            {t("upload")}
          </Link>
        </>
      )}
    </div>
  );

  if (!data || (!data.jobs.length && !data.events.length && !data.runs.length)) {
    return (
      <>
        <PageHeader title={t("title")} />
        <div className="p-4 md:p-5 xl:p-6">
          <div className="mx-auto grid max-w-md justify-items-center gap-4 py-16 text-center">
            <div className="grid gap-2">
              <h2 className="text-base font-semibold">{t("emptyTitle")}</h2>
              <p className="text-sm text-muted-foreground">{t("emptyBody")}</p>
            </div>
            {actions}
          </div>
        </div>
      </>
    );
  }

  return (
    <>
      <PageHeader title={t("title")} />
      <div className="mx-auto grid w-full max-w-6xl gap-6 p-4 md:p-5 xl:p-6">
        {actions}

        <Panel title={t("needsAction")} count={data.due.length}>
          {data.due.length === 0 ? (
            <Empty>{t("nothingDue")}</Empty>
          ) : (
            <ul className="divide-y">
              {data.due.map((d) => (
                <li key={`${d.job_id}-${d.candidate_id}`}>
                  <Link href={`/candidates/${d.candidate_id}`} className="flex min-h-11 flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-2.5 hover:bg-surface-subtle">
                    <span>
                      <span className="font-medium">{d.candidate_name}</span>
                      <span className="block text-xs text-muted-foreground">{t("inStage", { stage: d.stage_name, job: d.job_title })}</span>
                    </span>
                    <span className={d.overdue ? "flex items-center gap-1.5 text-xs font-medium text-warning" : "flex items-center gap-1.5 text-xs text-muted-foreground"}>
                      {d.overdue ? <AlertTriangleIcon className="size-3.5" aria-hidden /> : <ClockIcon className="size-3.5" aria-hidden />}
                      {d.overdue ? t("overdueSince", { when: when.format(new Date(d.due_at)) }) : t("dueAt", { when: when.format(new Date(d.due_at)) })}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <div className="grid gap-6 lg:grid-cols-2">
          <Panel title={t("myJobs")} count={data.jobs.length}>
            {data.jobs.length === 0 ? (
              <Empty>{t("noJobs")}</Empty>
            ) : (
              <ul className="divide-y">
                {data.jobs.map((j) => (
                  <li key={j.id}>
                    <Link href={`/jobs/${j.id}`} className="flex min-h-11 flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-2.5 hover:bg-surface-subtle">
                      <span>
                        <span className="font-medium">{j.title}</span>
                        <span className="block text-xs text-muted-foreground">
                          {t("jobCounts", { active: j.active, fresh: j.new_this_week })}
                          {j.overdue > 0 && <span className="font-medium text-warning"> · {t("overdue", { count: j.overdue })}</span>}
                        </span>
                      </span>
                      <JobStatusBadge status={j.status} />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          <Panel title={t("myRuns")} count={data.runs.length}>
            {data.runs.length === 0 ? (
              <Empty>{t("noRuns")}</Empty>
            ) : (
              <ul className="divide-y">
                {data.runs.map((r) => (
                  <li key={r.id}>
                    <Link href={`/jobs/${r.job_id}?tab=sourcing`} className="flex min-h-11 flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-2.5 hover:bg-surface-subtle">
                      <span>
                        <span className="font-medium">{r.job_title}</span>
                        <span className="block text-xs text-muted-foreground">{when.format(new Date(r.created_at))}</span>
                      </span>
                      <span className="text-xs text-muted-foreground">{t(`run.${r.status}`, { count: r.stage_counts.results ?? 0 })}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          <Panel title={t("myEvents")} count={data.events.length}>
            {data.events.length === 0 ? (
              <Empty>{t("noEvents")}</Empty>
            ) : (
              <ul className="divide-y">
                {data.events.map((e) => (
                  <li key={e.id}>
                    <Link href={`/events/${e.id}`} className="flex min-h-11 flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-2.5 hover:bg-surface-subtle">
                      <span>
                        <span className="font-medium">{e.name}</span>
                        <span className="block text-xs text-muted-foreground">
                          {e.start_date ? day.format(new Date(e.start_date)) : t("noDate")}
                          {e.end_date ? ` – ${day.format(new Date(e.end_date))}` : ""}
                        </span>
                      </span>
                      <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                        <BriefcaseIcon className="size-3.5" aria-hidden />
                        {t("eventJobs", { count: e.jobs })}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      </div>
    </>
  );
}

function Panel({ title, count, children }: { title: string; count: number; children: React.ReactNode }) {
  return (
    <section className="overflow-hidden rounded-lg border bg-surface">
      <h2 className="flex items-center gap-2 border-b px-4 py-3 text-sm font-semibold">
        {title}
        <span className="rounded-sm bg-surface-subtle px-1.5 text-xs font-normal tabular-nums text-muted-foreground">{count}</span>
      </h2>
      {children}
    </section>
  );
}

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="px-4 py-6 text-sm text-muted-foreground">{children}</p>;
}
