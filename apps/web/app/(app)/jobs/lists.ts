import { serverApi } from "@/lib/session";

// What the job form picks from: units, teams, people and processes.
export async function formLists() {
  const api = await serverApi();
  const [units, teams, members, processes] = await Promise.all([
    api.GET("/business-units", { cache: "no-store" }),
    api.GET("/teams", { cache: "no-store" }),
    api.GET("/members", { cache: "no-store" }),
    api.GET("/processes", { cache: "no-store" }),
  ]);
  return { units: units.data ?? [], teams: teams.data ?? [], members: members.data ?? [], processes: processes.data ?? [] };
}
