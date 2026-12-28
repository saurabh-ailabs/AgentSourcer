import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { PageHeader } from "@/components/page-header";
import { getMe, serverApi } from "@/lib/session";
import { ProcessList } from "./process-list";

export default async function ProcessesPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const t = await getTranslations("processes");
  const api = await serverApi();
  const [processes, templates, units, teams] = await Promise.all([
    api.GET("/processes", { cache: "no-store" }),
    api.GET("/process-templates", { cache: "no-store" }),
    api.GET("/business-units", { cache: "no-store" }),
    api.GET("/teams", { cache: "no-store" }),
  ]);
  return (
    <>
      <PageHeader title={t("title")} />
      <div className="mx-auto w-full max-w-5xl p-4 md:p-5 xl:p-6">
        <ProcessList
          processes={processes.data ?? []}
          templates={templates.data ?? []}
          units={units.data ?? []}
          teams={teams.data ?? []}
          canCreate={me.permissions.includes("processes.edit")}
        />
      </div>
    </>
  );
}
