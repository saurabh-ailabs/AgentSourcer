import { redirect } from "next/navigation";
import { getMe, serverApi } from "@/lib/session";
import { TeamList } from "./team-list";

export default async function TeamsPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const api = await serverApi();
  const [teams, members, units] = await Promise.all([
    api.GET("/teams", { cache: "no-store" }),
    api.GET("/members", { cache: "no-store" }),
    api.GET("/business-units", { cache: "no-store" }),
  ]);
  return (
    <TeamList
      teams={teams.data ?? []}
      members={members.data ?? []}
      units={units.data ?? []}
      canManage={me.permissions.includes("teams.manage")}
      scope={me.profile?.scope ?? "own_assigned"}
      reachBuIds={me.profile?.reach_bu_ids ?? []}
    />
  );
}
