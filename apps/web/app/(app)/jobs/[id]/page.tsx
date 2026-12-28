import { notFound, redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { JobForm } from "../job-form";
import { formLists } from "../lists";

export default async function JobPage({ params }: PageProps<"/jobs/[id]">) {
  const { id } = await params;
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const api = await serverApi();
  const path = { params: { path: { job_id: id } }, cache: "no-store" } as const;
  const [job, history, lists] = await Promise.all([api.GET("/jobs/{job_id}", path), api.GET("/jobs/{job_id}/history", path), formLists()]);
  if (!job.data) notFound();
  // Dates in the person's own timezone, formatted here so server and browser agree.
  const fmt = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short", timeZone: me.profile?.timezone ?? undefined });
  const items = (history.data ?? []).map((e) => ({ ...e, when: fmt.format(new Date(e.at)) }));
  return <JobForm job={job.data} history={items} {...lists} me={me.user.id} canSeePay={job.data.salary_visible} />;
}
