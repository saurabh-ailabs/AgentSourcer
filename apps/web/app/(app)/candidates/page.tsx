import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { LockIcon } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { getMe, serverApi } from "@/lib/session";
import { BankImport } from "./bank-import";
import { TalentBank } from "./talent-bank";

export default async function CandidatesPage() {
  const t = await getTranslations("candidates");
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const api = await serverApi();
  const [options, jobs, saved] = await Promise.all([
    api.GET("/bank/options", { cache: "no-store" }),
    api.GET("/jobs", { cache: "no-store" }),
    api.GET("/bank/saved-searches", { cache: "no-store" }),
  ]);
  return (
    <>
      <PageHeader title={t("title")} />
      {options.data ? (
        <>
          {options.data.can_edit && (
            <div className="px-4 pt-4 md:px-5 md:pt-5 xl:px-6 xl:pt-6">
              <BankImport />
            </div>
          )}
          <TalentBank options={options.data} jobs={jobs.data ?? []} saved={saved.data ?? []} userId={me.user.id} />
        </>
      ) : (
        <div className="p-4 md:p-5 xl:p-6">
          <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />
        </div>
      )}
    </>
  );
}
