import { notFound, redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { EventView } from "../event-view";
import { eventLists } from "../lists";

export default async function EventPage({ params, searchParams }: PageProps<"/events/[id]">) {
  const { id } = await params;
  const { tab } = await searchParams;
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const api = await serverApi();
  const path = { params: { path: { event_id: id } }, cache: "no-store" } as const;
  const [event, history, jobs, all, lists] = await Promise.all([
    api.GET("/events/{event_id}", path),
    api.GET("/events/{event_id}/history", path),
    api.GET("/jobs", { params: { query: { event_id: id } }, cache: "no-store" }),
    api.GET("/jobs", { cache: "no-store" }),
    eventLists(me.user.id),
  ]);
  if (!event.data) notFound();
  // Dates in the person's own timezone, formatted here so server and browser agree.
  const fmt = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short", timeZone: me.profile?.timezone ?? undefined });
  const items = (history.data ?? []).map((e) => ({ ...e, when: fmt.format(new Date(e.at)) }));
  return (
    <EventView
      event={event.data}
      history={items}
      jobs={jobs.data ?? []}
      allJobs={all.data ?? []}
      lists={lists}
      canCreateJobs={me.permissions.includes("jobs.edit")}
      canImport={me.permissions.includes("pipeline.move")}
      tab={tab}
    />
  );
}
