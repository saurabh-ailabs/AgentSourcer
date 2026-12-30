import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { LockIcon } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { getMe, serverApi } from "@/lib/session";
import { NewPool, PoolList } from "./pool-list";

export default async function PoolsPage() {
  const t = await getTranslations("bank");
  const n = await getTranslations("nav");
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const options = await (await serverApi()).GET("/bank/options", { cache: "no-store" });
  const data = options.data;
  return (
    <>
      <PageHeader title={t("poolsTitle")} parent={{ href: "/candidates", label: n("candidates") }} action={data?.can_edit ? <NewPool /> : undefined} />
      <div className="grid gap-4 p-4 md:p-5 xl:p-6">
        {data ? <PoolList pools={data.pools} /> : <EmptyState icon={LockIcon} title={t("poolsTitle")} body={(await getTranslations("candidates"))("noAccessBody")} />}
      </div>
    </>
  );
}
