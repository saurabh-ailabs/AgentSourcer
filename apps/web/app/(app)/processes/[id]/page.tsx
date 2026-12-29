import { notFound, redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { ProcessEditor } from "./process-editor";

export default async function ProcessPage({ params, searchParams }: PageProps<"/processes/[id]">) {
  const { id } = await params;
  const { tab } = await searchParams;
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const api = await serverApi();
  const [process, history, units, teams, jobs] = await Promise.all([
    api.GET("/processes/{process_id}", { params: { path: { process_id: id } }, cache: "no-store" }),
    api.GET("/processes/{process_id}/history", { params: { path: { process_id: id } }, cache: "no-store" }),
    api.GET("/business-units", { cache: "no-store" }),
    api.GET("/teams", { cache: "no-store" }),
    api.GET("/jobs", { params: { query: { process_id: id } }, cache: "no-store" }),
  ]);
  if (!process.data) notFound();
  // Dates in the person's own timezone, formatted here so server and browser agree.
  const fmt = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short", timeZone: me.profile?.timezone ?? undefined });
  const items = (history.data ?? []).map((e) => ({ ...e, when: fmt.format(new Date(e.at)) }));
  return <ProcessEditor process={process.data} start={process.data} history={items} jobs={jobs.data ?? []} units={units.data ?? []} teams={teams.data ?? []} tab={tab} />;
}
