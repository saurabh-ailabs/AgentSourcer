import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { CareersSettings } from "./careers-settings";

export default async function CareersSettingsPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const { data } = me.permissions.includes("careers.manage") ? await (await serverApi()).GET("/settings/careers", { cache: "no-store" }) : { data: undefined };
  return <CareersSettings initial={data ?? null} />;
}
