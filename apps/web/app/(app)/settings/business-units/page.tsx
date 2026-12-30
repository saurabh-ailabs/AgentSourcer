import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { UnitList } from "./unit-list";

export default async function BusinessUnitsPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const { data } = await (await serverApi()).GET("/business-units", { cache: "no-store" });
  return (
    <UnitList
      units={data ?? []}
      canManage={me.permissions.includes("bu.manage")}
      wholeWorkspace={me.profile?.scope === "tenant"}
    />
  );
}
