import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { PageHeader } from "@/components/page-header";
import { getMe, serverApi } from "@/lib/session";
import { WorkspaceDashboard } from "./workspace-dashboard";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("nav"))("dashboards") };
}

export default async function DashboardsPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const t = await getTranslations("nav");
  const api = await serverApi();
  const [units, teams, members, jobs, events] = await Promise.all([
    api.GET("/business-units", { cache: "no-store" }),
    api.GET("/teams", { cache: "no-store" }),
    api.GET("/members", { cache: "no-store" }),
    api.GET("/jobs", { cache: "no-store" }),
    api.GET("/events", { cache: "no-store" }),
  ]);
  return (
    <>
      <PageHeader title={t("dashboards")} />
      <div className="mx-auto w-full max-w-7xl p-4 md:p-5 xl:p-6">
        <WorkspaceDashboard
          allowed={me.permissions.includes("dashboards.view")}
          units={(units.data ?? []).map((u) => ({ id: u.id, name: u.name }))}
          teams={(teams.data ?? []).map((x) => ({ id: x.id, name: x.name }))}
          myTeams={(teams.data ?? []).filter((x) => x.member_ids.includes(me.user.id)).map((x) => ({ id: x.id, name: x.name }))}
          jobs={(jobs.data ?? []).map((j) => ({ id: j.id, name: j.title })).sort((a, b) => a.name.localeCompare(b.name))}
          events={(events.data ?? []).map((e) => ({ id: e.id, name: e.name }))}
          people={(members.data ?? []).filter((m) => m.status === "active").map((m) => ({ id: m.user_id, name: m.full_name || m.email }))}
        />
      </div>
    </>
  );
}
