import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { JobList } from "./job-list";

export default async function JobsPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const api = await serverApi();
  const [jobs, members] = await Promise.all([api.GET("/jobs", { cache: "no-store" }), api.GET("/members", { cache: "no-store" })]);
  return <JobList page jobs={jobs.data ?? []} members={members.data} canCreate={me.permissions.includes("jobs.edit")} />;
}
