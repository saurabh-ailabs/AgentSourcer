import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import type { Schemas } from "api-client";
import { getMe, serverApi } from "@/lib/session";
import { ProcessEditor } from "../[id]/process-editor";

const VISIBILITY = ["tenant", "bu", "team", "private"] as const;

// A draft built from the picked template; nothing is stored until the user presses Create.
export default async function NewProcessPage({ searchParams }: PageProps<"/processes/new">) {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  if (!me.permissions.includes("processes.edit")) redirect("/processes");
  const q = await searchParams;
  const one = (k: string) => (typeof q[k] === "string" ? (q[k] as string) : null);
  const t = await getTranslations("processes");
  const api = await serverApi();
  const [templates, units, teams] = await Promise.all([
    api.GET("/process-templates", { cache: "no-store" }),
    api.GET("/business-units", { cache: "no-store" }),
    api.GET("/teams", { cache: "no-store" }),
  ]);
  const template = templates.data?.find((x) => x.key === one("template"));
  const visibility = VISIBILITY.find((v) => v === one("visibility")) ?? "tenant";
  const start: Schemas["ProcessIn"] = {
    name: one("name")?.slice(0, 120) || template?.name || "",
    description: null,
    visibility,
    bu_id: visibility === "bu" ? one("bu_id") : null,
    team_id: visibility === "team" ? one("team_id") : null,
    stages: template?.stages ?? [
      { name: t("newStage"), type: "sourced", color: "slate", sla_days: null, statuses: [{ name: t("newStatus"), category: "not_started", is_default: true }] },
    ],
  };
  return <ProcessEditor process={null} start={start} units={units.data ?? []} teams={teams.data ?? []} />;
}
