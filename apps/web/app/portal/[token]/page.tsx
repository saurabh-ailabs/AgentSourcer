import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { ClockIcon } from "lucide-react";
import { publicApi } from "@/lib/public";
import { CareersShell } from "../../careers/[slug]/careers-shell";
import { PortalSteps } from "./portal-steps";

// The link is the key: keep it out of search engines and out of Referer headers sent to the
// assessment or privacy pages it links to.
export const metadata: Metadata = { robots: { index: false, follow: false }, referrer: "no-referrer" };

// shortcut: default theme, not the workspace brand theme; add when careers theming is shared.
export default async function PortalPage({ params }: PageProps<"/portal/[token]">) {
  const { token } = await params;
  const { data } = await publicApi().GET("/public/portal/{token}", { params: { path: { token } }, cache: "no-store" });
  if (!data) notFound();
  const t = await getTranslations("portalPublic");
  const closed = data.state === "expired" || data.state === "revoked";
  return (
    <CareersShell theme={null} embed={false}>
      <div className="mx-auto grid max-w-2xl gap-6">
        <header className="grid gap-1">
          <p className="text-sm font-medium text-muted-foreground">{data.company}</p>
          <h1 className="text-2xl font-semibold tracking-tight md:text-3xl">{data.job_title}</h1>
        </header>
        {closed ? (
          <section className="grid gap-2 rounded-lg border bg-surface p-6">
            <h2 className="flex items-center gap-2 text-base font-semibold">
              <ClockIcon className="size-5 text-muted-foreground" aria-hidden />
              {t(data.state === "expired" ? "expiredTitle" : "revokedTitle")}
            </h2>
            <p className="text-sm text-muted-foreground">{t("closedBody", { company: data.company })}</p>
          </section>
        ) : (
          <PortalSteps token={token} initial={data} />
        )}
      </div>
    </CareersShell>
  );
}
