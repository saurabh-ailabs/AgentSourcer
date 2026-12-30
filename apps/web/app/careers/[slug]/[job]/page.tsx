import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { ArrowLeftIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { publicApi } from "@/lib/public";
import { CareersShell } from "../careers-shell";
import { JobFacts } from "../job-facts";
import { ApplyForm } from "./apply-form";

async function load(slug: string, job: string, ref?: string) {
  const { data } = await publicApi().GET("/public/careers/{slug}/jobs/{job_slug}", { params: { path: { slug, job_slug: job }, query: { ref } }, cache: "no-store" });
  return data;
}

export async function generateMetadata({ params }: PageProps<"/careers/[slug]/[job]">): Promise<Metadata> {
  const { slug, job } = await params;
  const d = await load(slug, job);
  return d ? { title: { absolute: `${d.title} · ${d.company}` }, description: d.description?.slice(0, 160) } : {};
}

// JobPosting structured data, so search engines (Google for Jobs) can list the job (PRD §6.7).
function structuredData(d: Schemas["PublicJobDetail"]) {
  const data = {
    "@context": "https://schema.org",
    "@type": "JobPosting",
    title: d.title,
    description: d.description ?? d.title,
    datePosted: d.published_at?.slice(0, 10),
    hiringOrganization: { "@type": "Organization", name: d.company },
    jobLocation: d.locations.map((p) => ({ "@type": "Place", address: { "@type": "PostalAddress", addressLocality: p.name, addressCountry: p.country_code } })),
    ...(d.work_mode === "remote" && { jobLocationType: "TELECOMMUTE" }),
    directApply: true,
  };
  // "<" escaped so text from the description can't close the script tag.
  return JSON.stringify(data).replace(/</g, "\\u003c");
}

export default async function CareersJobPage({ params, searchParams }: PageProps<"/careers/[slug]/[job]">) {
  const { slug, job } = await params;
  const sp = await searchParams;
  const embed = sp.embed === "1";
  const ref = typeof sp.ref === "string" ? sp.ref : undefined;
  const d = await load(slug, job, ref);
  if (!d) notFound();
  const t = await getTranslations("careers");
  return (
    <CareersShell theme={d.theme_key} embed={embed}>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: structuredData(d) }} />
      <Link href={`/careers/${slug}${embed ? "?embed=1" : ""}`} className="mb-6 inline-flex min-h-11 items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" aria-hidden />
        {t("allRoles", { company: d.company })}
      </Link>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <article className="grid gap-4 rounded-lg border bg-surface p-5 md:p-6">
          <header className="grid gap-1">
            <p className="text-sm font-medium text-muted-foreground">{d.company}</p>
            <h1 className="text-2xl font-semibold tracking-tight md:text-3xl">{d.title}</h1>
            <JobFacts job={d} />
          </header>
          {d.description && <div className="text-sm leading-relaxed whitespace-pre-line">{d.description}</div>}
        </article>
        <ApplyForm slug={slug} job={d} refToken={d.referred ? ref : undefined} />
      </div>
    </CareersShell>
  );
}
