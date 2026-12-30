import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { getMe, serverApi } from "@/lib/session";
import { NotificationList } from "./notification-list";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("nav"))("notifications") };
}

export default async function NotificationsPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const { data } = await (await serverApi()).GET("/notifications", { cache: "no-store" });
  // Times in the person's own timezone, formatted here so server and browser agree.
  const fmt = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short", timeZone: me.profile?.timezone ?? undefined });
  const items = (data?.items ?? []).map((n) => ({ ...n, when: fmt.format(new Date(n.created_at)) }));
  return <NotificationList initial={items} />;
}
