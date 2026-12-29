import { notFound, redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { PageHeader } from "@/components/page-header";
import { getMe, serverApi } from "@/lib/session";
import { TalentBank } from "../../talent-bank";
import { PoolActions } from "./pool-actions";

export default async function PoolPage({ params }: PageProps<"/candidates/pools/[id]">) {
  const { id } = await params;
  const t = await getTranslations("bank");
  const me = await getMe();
  if (!me) redirect("/sign-in");
  const api = await serverApi();
  const [options, jobs] = await Promise.all([api.GET("/bank/options", { cache: "no-store" }), api.GET("/jobs", { cache: "no-store" })]);
  const pool = options.data?.pools.find((p) => p.id === id);
  if (!options.data || !pool) notFound();
  return (
    <>
      <PageHeader title={pool.name} parent={{ href: "/candidates/pools", label: t("poolsTitle") }} action={options.data.can_edit ? <PoolActions pool={pool} /> : undefined} />
      <TalentBank key={pool.id} options={options.data} jobs={jobs.data ?? []} saved={[]} userId={me.user.id} pool={pool} />
    </>
  );
}
