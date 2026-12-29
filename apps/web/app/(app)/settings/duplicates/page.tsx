import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { DuplicateRules } from "./duplicate-rules";

export default async function DuplicatesPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const { data } = await (await serverApi()).GET("/settings/duplicates", { cache: "no-store" });
  return <DuplicateRules rules={data?.rules ?? null} canEdit={me.permissions.includes("users.manage")} />;
}
