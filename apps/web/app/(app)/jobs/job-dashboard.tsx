"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ChartColumnIcon, Loader2Icon, LockIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { ChartCard, Columns, HBars } from "@/components/chart";
import { EmptyState } from "@/components/empty-state";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";

type Dashboard = Schemas["JobDashboard"];
const RANGES = ["all", "30", "90"] as const;
type Range = (typeof RANGES)[number];

// The job's Dashboard tab (PRD §11.1): headline numbers, the funnel, time in each stage,
// where candidates came from, and how well they fit. Counts cover candidates added in the range.
export function JobDashboard({ jobId }: { jobId: string }) {
  const t = useTranslations("jobDashboard");
  const src = useTranslations("candidates.source");
  const locale = useLocale();
  const [range, setRange] = useState<Range>("all");
  const [data, setData] = useState<Dashboard | null | "forbidden">(null);

  useEffect(() => {
    const since = range === "all" ? undefined : new Date(Date.now() - Number(range) * 86_400_000).toISOString();
    let live = true;
    void api.GET("/jobs/{job_id}/dashboard", { params: { path: { job_id: jobId }, query: { since } } }).then(({ data: d, response }) => {
      if (live) setData(d ?? (response.status === 403 ? "forbidden" : null));
    });
    return () => {
      live = false;
    };
  }, [jobId, range]);

  if (data === "forbidden") return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;
  const pct = new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 0 });
  const num = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 });

  return (
    <div className="grid gap-4">
      <div className="flex items-end justify-between gap-3">
        <div className="grid gap-1.5">
          <Label htmlFor="dash-range">{t("range")}</Label>
          <Select id="dash-range" value={range} onChange={(e) => { setData(null); setRange(e.target.value as Range); }} className="w-44">
            {RANGES.map((r) => <option key={r} value={r}>{t(`ranges.${r}`)}</option>)}
          </Select>
        </div>
      </div>

      {!data ? (
        <div className="flex justify-center py-16" role="status">
          <Loader2Icon className="size-5 animate-spin text-muted-foreground" aria-hidden />
          <span className="sr-only">{t("loading")}</span>
        </div>
      ) : data.total === 0 ? (
        <EmptyState icon={ChartColumnIcon} title={t("emptyTitle")} body={t("emptyBody")} />
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label={t("candidates")} value={String(data.total)} />
            <Stat label={t("hired")} value={t("ofOpenings", { hired: data.openings.hired, openings: data.openings.openings })} />
            <Stat label={t("daysOpen")} value={String(data.openings.days_open)} />
            <Stat label={t("sourced")} value={t("acceptedOfFound", { accepted: data.sourcing.accepted, found: data.sourcing.found })} hint={t("runs", { count: data.sourcing.runs })} />
          </dl>

          <div className="grid gap-4 lg:grid-cols-2">
            <ChartCard
              title={t("funnel")}
              description={t("funnelHint")}
              file="funnel"
              rows={{ head: [t("stage"), t("reached"), t("conversion"), t("now"), t("dropped")], body: data.funnel.map((f) => [f.name, f.reached, f.conversion == null ? "" : pct.format(f.conversion), f.now, f.dropped]) }}
            >
              <HBars
                data={data.funnel.map((f) => ({ name: f.name, value: f.reached, label: f.conversion == null ? String(f.reached) : `${f.reached} · ${pct.format(f.conversion)}` }))}
                format={(v, p) => t("funnelTip", { reached: v, now: Number(data.funnel.find((f) => f.name === p.name)?.now ?? 0), dropped: Number(data.funnel.find((f) => f.name === p.name)?.dropped ?? 0) })}
              />
            </ChartCard>

            <ChartCard
              title={t("time")}
              description={t("timeHint")}
              file="time-in-stage"
              rows={{ head: [t("stage"), t("avgDays"), t("medianDays"), t("stays"), t("limit"), t("overdue")], body: data.times.map((s) => [s.name, s.avg_days ?? "", s.median_days ?? "", s.stays, s.sla_days ?? "", s.breaches]) }}
            >
              <HBars
                data={data.times.filter((s) => s.stays > 0 || s.breaches > 0).map((s) => ({
                  name: s.name,
                  value: s.avg_days ?? 0,
                  label: [s.avg_days == null ? "" : t("days", { n: num.format(s.avg_days) }), s.breaches ? t("overdueCount", { count: s.breaches }) : ""].filter(Boolean).join(" · "),
                }))}
                format={(v) => t("avgTip", { n: num.format(v) })}
              />
            </ChartCard>

            <ChartCard
              title={t("sources")}
              file="sources"
              rows={{ head: [t("source"), t("added"), t("advanced"), t("hired")], body: data.sources.map((s) => [src(s.source), s.added, s.advanced, s.hired]) }}
            >
              <HBars
                data={data.sources.map((s) => ({ name: src(s.source), value: s.added, label: t("sourceLabel", { added: s.added, advanced: s.advanced }) }))}
                format={(v) => t("addedTip", { count: v })}
              />
            </ChartCard>

            <ChartCard
              title={t("scores")}
              description={t("scoresHint")}
              file="match-scores"
              rows={{ head: [t("scoreRange"), t("candidates")], body: data.scores.map((n, i) => [`${i * 10}–${i === 9 ? 100 : i * 10 + 9}`, n]) }}
            >
              <Columns data={data.scores.map((n, i) => ({ name: String(i * 10), value: n }))} format={(v, p) => t("scoreTip", { count: v, from: Number(p.name), to: Number(p.name) === 90 ? 100 : Number(p.name) + 9 })} />
            </ChartCard>
          </div>
        </>
      )}
    </div>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border bg-surface p-4">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-2xl font-semibold tabular-nums">{value}</dd>
      {hint && <dd className="mt-0.5 text-xs text-muted-foreground">{hint}</dd>}
    </div>
  );
}
