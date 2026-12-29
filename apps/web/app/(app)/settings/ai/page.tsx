import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { AiSettings } from "./ai-settings";

export default async function AiPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const allowed = me.permissions.includes("integrations.manage");
  const { data } = allowed ? await (await serverApi()).GET("/settings/ai", { cache: "no-store" }) : { data: undefined };
  return <AiSettings status={data ?? null} />;
}
