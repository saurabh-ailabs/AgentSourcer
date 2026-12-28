import { getTranslations } from "next-intl/server";
import { PageHeader } from "@/components/page-header";

export default async function HomePage() {
  const t = await getTranslations("home");
  return (
    <>
      <PageHeader title={t("title")} />
      <div className="p-4 md:p-5 xl:p-6">
        <div className="mx-auto grid max-w-md justify-items-center gap-2 py-16 text-center">
          <h2 className="text-base font-semibold">{t("emptyTitle")}</h2>
          <p className="text-sm text-muted-foreground">{t("emptyBody")}</p>
        </div>
      </div>
    </>
  );
}
