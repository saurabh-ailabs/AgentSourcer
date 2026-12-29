import { getTranslations } from "next-intl/server";
import { UsersIcon } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";

// shortcut: a placeholder until talent bank search (PRD §8.5) is built; candidates are reached
// from a job's Candidates tab for now.
export default async function CandidatesPage() {
  const t = await getTranslations("candidates");
  return (
    <>
      <PageHeader title={t("title")} />
      <div className="p-4 md:p-5 xl:p-6">
        <EmptyState icon={UsersIcon} title={t("bankTitle")} body={t("bankBody")} />
      </div>
    </>
  );
}
