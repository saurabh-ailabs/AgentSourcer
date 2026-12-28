import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { PageHeader } from "@/components/page-header";
import { getMe, serverApi } from "@/lib/session";
import { EventList } from "./event-list";
import { eventLists } from "./lists";

export default async function EventsPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const t = await getTranslations("events");
  const api = await serverApi();
  const [events, lists] = await Promise.all([api.GET("/events", { cache: "no-store" }), eventLists(me.user.id)]);
  return (
    <>
      <PageHeader title={t("title")} />
      <div className="mx-auto w-full max-w-5xl p-4 md:p-5 xl:p-6">
        <EventList events={events.data ?? []} canCreate={me.permissions.includes("events.edit")} lists={lists} />
      </div>
    </>
  );
}
