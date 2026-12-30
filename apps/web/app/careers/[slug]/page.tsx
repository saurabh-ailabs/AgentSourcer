import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { ChevronRightIcon, MapPinIcon } from "lucide-react";
import { publicApi } from "@/lib/public";
import { CareersShell } from "./careers-shell";
import { JobFacts } from "./job-facts";

async function load(slug: string) {
  const { data } = await publicApi().GET("/public/careers/{slug}", { params: { path: { slug } }, cache: "no-store" });
  return data;
}

export async function generateMetadata({ params }: PageProps<"/careers/[slug]">): Promise<Metadata> {
  const page = await load((await params).slug);
  const t = await getTranslations("careers");
  return page ? { title: { absolute: t("pageTitle", { company: page.name }) } } : {};
}

// A workspace's public careers page (PRD §6.7): its open public jobs. ?embed=1 is the version
// shown inside the workspace's own site (an iframe), without the page frame.
export default async function CareersPage({ params, searchParams }: PageProps<"/careers/[slug]">) {
  const { slug } = await params;
  const embed = (await searchParams).embed === "1";
  const page = await load(slug);
  if (!page) notFound();
  const t = await getTranslations("careers");
  const q = embed ? "?embed=1" : "";
  return (
    <CareersShell theme={page.theme_key} embed={embed}>
      {!embed && (
        <header className="mb-8">
          <p className="text-sm font-medium text-muted-foreground">{page.name}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-tight md:text-4xl">{t("heading")}</h1>
        </header>
      )}
      <h2 className="mb-3 text-sm font-medium text-muted-foreground">{t("openRoles", { count: page.jobs.length })}</h2>
      {page.jobs.length ? (
        <ul className="grid gap-3">
          {page.jobs.map((j) => (
            <li key={j.slug}>
              <Link href={`/careers/${slug}/${j.slug}${q}`} className="group flex min-h-11 items-center gap-4 rounded-lg border bg-surface p-4 transition-colors duration-(--duration-fast) ease-standard hover:border-primary focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-primary/15 md:p-5">
                <div className="grid min-w-0 flex-1 gap-1">
                  <span className="text-base font-semibold group-hover:text-primary">{j.title}</span>
                  <JobFacts job={j} />
                </div>
                <ChevronRightIcon className="size-5 shrink-0 text-subtle-foreground" aria-hidden />
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <div className="flex flex-col items-center rounded-lg border border-dashed bg-surface px-6 py-12 text-center">
          <MapPinIcon className="mb-3 size-5 text-muted-foreground" aria-hidden />
          <p className="text-base font-semibold">{t("noJobsTitle")}</p>
          <p className="mt-1 max-w-sm text-sm text-muted-foreground">{t("noJobsBody")}</p>
        </div>
      )}
    </CareersShell>
  );
}
