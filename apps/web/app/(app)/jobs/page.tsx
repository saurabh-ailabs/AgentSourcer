import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { PageHeader } from "@/components/page-header";
import { getMe, serverApi } from "@/lib/session";
import { JobList } from "./job-list";

export default async function JobsPage() {
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const t = await getTranslations("jobs");
  const api = await serverApi();
  const jobs = await api.GET("/jobs", { cache: "no-store" });
  return (
    <>
      <PageHeader title={t("title")} />
      <div className="mx-auto w-full max-w-5xl p-4 md:p-5 xl:p-6">
        <JobList jobs={jobs.data ?? []} canCreate={me.permissions.includes("jobs.edit")} />
      </div>
    </>
  );
}
