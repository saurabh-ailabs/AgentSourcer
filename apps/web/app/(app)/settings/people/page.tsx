import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { PeopleList } from "./people-list";

export default async function PeoplePage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const api = await serverApi();
  const [members, roles, units] = await Promise.all([
    api.GET("/members", { cache: "no-store" }),
    api.GET("/roles", { cache: "no-store" }),
    api.GET("/business-units", { cache: "no-store" }),
  ]);
  return (
    <PeopleList
      members={members.data ?? []}
      roles={roles.data ?? []}
      units={units.data ?? []}
      meId={me.user.id}
      canManage={me.permissions.includes("users.manage")}
    />
  );
}
