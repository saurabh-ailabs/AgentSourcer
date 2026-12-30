import { notFound, redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { JobView } from "../job-view";
import { formLists } from "../lists";

export default async function JobPage({ params, searchParams }: PageProps<"/jobs/[id]">) {
  const { id } = await params;
  const { tab, view } = await searchParams;
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const api = await serverApi();
  const path = { params: { path: { job_id: id } }, cache: "no-store" } as const;
  const [job, history, candidates, events, lists] = await Promise.all([
    api.GET("/jobs/{job_id}", path),
    api.GET("/jobs/{job_id}/history", path),
    api.GET("/jobs/{job_id}/candidates", path), // 403 without candidates.view: shown as no access
    api.GET("/events", { cache: "no-store" }),
    formLists(),
  ]);
  if (!job.data) notFound();
  // Dates in the person's own timezone, formatted here so server and browser agree.
  const fmt = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short", timeZone: me.profile?.timezone ?? undefined });
  const items = (history.data ?? []).map((e) => ({ ...e, when: fmt.format(new Date(e.at)) }));
  return <JobView job={job.data} history={items} updated={fmt.format(new Date(job.data.updated_at))} events={events.data ?? []} candidates={candidates.data ?? null} canMove={me.permissions.includes("pipeline.move")} canExplain={me.permissions.includes("sourcing.run")} tab={tab} view={view} {...lists} me={me.user.id} canSeePay={job.data.salary_visible} />;
}
