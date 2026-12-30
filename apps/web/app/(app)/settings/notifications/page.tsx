import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { NotificationSettings } from "./notification-settings";

export default async function NotificationSettingsPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const { data } = await (await serverApi()).GET("/settings/notifications", { cache: "no-store" });
  if (!data) redirect("/settings");
  return <NotificationSettings initial={data} />;
}
