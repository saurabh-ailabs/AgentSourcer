import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { SourcesSettings } from "./sources-settings";

export default async function SourcesPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const allowed = me.permissions.includes("integrations.manage");
  const { data } = allowed ? await (await serverApi()).GET("/settings/sources", { cache: "no-store" }) : { data: undefined };
  return <SourcesSettings status={data ?? null} />;
}
