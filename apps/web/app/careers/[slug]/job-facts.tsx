import { getTranslations } from "next-intl/server";
import type { Schemas } from "api-client";

// Where, how and how much experience, in one muted line.
export async function JobFacts({ job }: { job: Schemas["PublicJob"] }) {
  const t = await getTranslations("careers");
  const j = await getTranslations("jobs");
  const facts = [
    job.locations.map((p) => p.name).join(", "),
    job.work_mode && j(`workMode.${job.work_mode}`),
    job.exp_min !== null && job.exp_max !== null ? t("years", { min: job.exp_min, max: job.exp_max }) : job.exp_min !== null ? t("yearsMin", { min: job.exp_min }) : null,
  ].filter((x): x is string => !!x);
  return <span className="text-sm text-muted-foreground">{facts.join(" · ")}</span>;
}
