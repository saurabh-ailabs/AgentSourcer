import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { UsersIcon } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { getMe } from "@/lib/session";
import { BankImport } from "./bank-import";

// shortcut: a placeholder until talent bank search (PRD §8.5) is built; candidates are reached
// from a job's Candidates tab for now. Importing straight into the bank works already.
export default async function CandidatesPage() {
  const t = await getTranslations("candidates");
  const me = await getMe();
  if (!me) redirect("/sign-in");
  return (
    <>
      <PageHeader title={t("title")} />
      <div className="grid gap-4 p-4 md:p-5 xl:p-6">
        {me.permissions.includes("pipeline.move") && <BankImport />}
        <EmptyState icon={UsersIcon} title={t("bankTitle")} body={t("bankBody")} />
      </div>
    </>
  );
}
