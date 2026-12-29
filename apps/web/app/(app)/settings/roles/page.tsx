import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { RoleList } from "./role-list";

export default async function RolesPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const { data } = await (await serverApi()).GET("/roles", { cache: "no-store" });
  return <RoleList roles={data ?? []} canManage={me.permissions.includes("roles.manage")} platformAdmin={me.platform_admin ?? false} />;
}
