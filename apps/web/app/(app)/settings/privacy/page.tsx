import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { PrivacySettings } from "./privacy-settings";

export default async function PrivacyPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  // 403 below whole-workspace reach: the page shows its no-access state.
  const { data } = me.permissions.includes("data.export") ? await (await serverApi()).GET("/settings/privacy", { cache: "no-store" }) : { data: undefined };
  return <PrivacySettings initial={data ?? null} timezone={me.profile?.timezone ?? "UTC"} />;
}
