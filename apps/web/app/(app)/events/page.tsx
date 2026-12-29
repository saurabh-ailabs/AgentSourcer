import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { EventList } from "./event-list";
import { eventLists } from "./lists";

export default async function EventsPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const api = await serverApi();
  const [events, lists] = await Promise.all([api.GET("/events", { cache: "no-store" }), eventLists(me.user.id)]);
  return <EventList events={events.data ?? []} canCreate={me.permissions.includes("events.edit")} lists={lists} />;
}
