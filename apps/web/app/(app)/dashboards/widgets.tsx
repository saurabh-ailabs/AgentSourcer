"use client";

import Link from "next/link";
import { useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ClockIcon, TriangleAlertIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { AreaTrend, ChartCard, Columns, Donut, Funnel, GroupedColumns, heat, Legend, OTHER, SLOT, Spark } from "@/components/chart";
import { Button } from "@/components/ui/button";

export type Data = Schemas["WorkspaceDashboard"];
export type WidgetId = Schemas["Widget"]["id"];
export type Size = Schemas["Widget"]["size"];

// Each source keeps one colour (§10.2: colour follows the entity).
const SOURCE_SLOT: Record<string, number> = { bank: 0, sourcing: 1, careers: 2, manual: 3, resume: 4, excel: 5, referral: 6 };
const sourceColor = (s: string) => (s in SOURCE_SLOT ? SLOT[SOURCE_SLOT[s]] : OTHER);
const WAIT_TYPES = ["sourced", "screening", "assessment", "interview", "offer"] as const;
const live = (jobs: Data["jobs"]) => jobs.filter((j) => j.status === "open" || j.status === "on_hold");

function useFmt() {
  const locale = useLocale();
  return {
    num: new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }),
    pct: new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 0 }),
    label(at: string, unit: Data["unit"]) {
      const d = new Date(at);
      return unit === "month"
        ? d.toLocaleDateString(locale, { month: "short", year: "2-digit", timeZone: "UTC" })
        : d.toLocaleDateString(locale, { day: "numeric", month: "short", timeZone: "UTC" });
    },
  };
}

function Empty({ text }: { text: string }) {
  return <p className="py-8 text-center text-sm text-muted-foreground">{text}</p>;
}

// --- Headline numbers -----------------------------------------------------------------------

function Tile({ label, value, hint, spark, warn = false }: { label: string; value: string; hint: string; spark?: number[]; warn?: boolean }) {
  return (
    <div className="grid content-between gap-1 rounded-lg border bg-surface p-4">
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="flex items-end justify-between gap-2">
        <span className="text-2xl font-semibold tabular-nums">{value}</span>
        {spark && <Spark values={spark} />}
      </dd>
      <dd className={warn ? "flex items-center gap-1 text-xs font-medium text-warning" : "text-xs text-muted-foreground"}>
        {warn && <TriangleAlertIcon className="size-3.5" aria-hidden />}
        {hint}
      </dd>
    </div>
  );
}

export function Kpis({ data }: { data: Data }) {
  const t = useTranslations("dashboards");
  const { num, pct } = useFmt();
  const days = (v: number | null | undefined) => (v == null ? "–" : t("days", { n: num.format(v) }));
  const prev = data.previous;
  const change = (now: number, before: number | undefined) => {
    if (before == null) return null;
    const d = now - before;
    return d === 0 ? t("delta.same") : t(d > 0 ? "delta.more" : "delta.fewer", { n: Math.abs(d) });
  };
  const faster = (now: number | null, before: number | null | undefined) => {
    if (now == null || before == null) return null;
    const d = Math.round((now - before) * 10) / 10;
    return d === 0 ? t("delta.same") : t(d < 0 ? "delta.faster" : "delta.slower", { n: num.format(Math.abs(d)) });
  };
  return (
    <dl className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
      <Tile label={t("openJobs")} value={String(data.open_jobs)} hint={t("onHold", { count: data.on_hold_jobs })} />
      <Tile label={t("hires")} value={String(data.hires)} hint={change(data.hires, prev?.hires) ?? t("filled", { count: data.filled_jobs })} spark={data.trend.map((p) => p.hires)} />
      <Tile label={t("timeToHireLabel")} value={days(data.time_to_hire_days)} hint={faster(data.time_to_hire_days, prev?.time_to_hire_days) ?? t("addedToHired")} />
      <Tile label={t("timeToFill")} value={days(data.time_to_fill_days)} hint={t("filled", { count: data.filled_jobs })} />
      <Tile label={t("offerAcceptance")} value={data.offer_acceptance == null ? "–" : pct.format(data.offer_acceptance)} hint={t("offers", { count: data.offers })} />
      <Tile label={t("overdueLabel")} value={String(data.health.overdue)} hint={t("ofActive", { count: data.health.active })} warn={data.health.overdue > 0} />
    </dl>
  );
}

// --- Charts ---------------------------------------------------------------------------------

export function FunnelWidget({ data }: { data: Data }) {
  const t = useTranslations("dashboards");
  const types = useTranslations("processes.types");
  const { pct } = useFmt();
  const first = data.funnel[0]?.reached ?? 0;
  return (
    <ChartCard title={t("w.funnel.title")} description={t("w.funnel.body")} file="hiring-funnel" rows={{ head: [t("stage"), t("reached"), t("movedOnHead")], body: data.funnel.map((f) => [types(f.type), f.reached, f.conversion == null ? "–" : pct.format(f.conversion)]) }}>
      {first === 0 ? <Empty text={t("noCandidates")} /> : (
        <Funnel
          steps={data.funnel.map((f) => ({ name: types(f.type), value: f.reached }))}
          value={(v, i) => (i ? t("ofFirst", { share: pct.format(v / first) }) : "")}
          moved={(share) => t("movedOn", { share: pct.format(share) })}
          worst={t("biggestDrop")}
        />
      )}
    </ChartCard>
  );
}

export function TrendWidget({ data }: { data: Data }) {
  const t = useTranslations("dashboards");
  const { label } = useFmt();
  const rows = data.trend.map((p) => ({ label: label(p.start, data.unit), offers: p.offers, hires: p.hires, added: p.added }));
  return (
    <ChartCard title={t("w.trend.title")} description={t(`w.trend.body.${data.unit}`)} file="hires-and-offers" rows={{ head: [t("when"), t("addedHead"), t("offersHead"), t("hires")], body: rows.map((r) => [r.label, r.added, r.offers, r.hires]) }}>
      {rows.every((r) => !r.hires && !r.offers) ? <Empty text={t("noHires")} /> : (
        <div className="grid gap-2">
          <Legend items={[{ name: t("offersHead"), color: SLOT[1] }, { name: t("hires"), color: SLOT[0] }]} />
          <GroupedColumns data={rows} series={[{ key: "offers", name: t("offersHead"), color: SLOT[1] }, { key: "hires", name: t("hires"), color: SLOT[0] }]} />
        </div>
      )}
    </ChartCard>
  );
}

export function SourcesWidget({ data }: { data: Data }) {
  const t = useTranslations("dashboards");
  const src = useTranslations("candidates.source");
  const total = data.sources.reduce((a, s) => a + s.added, 0);
  const slices = [...data.sources].sort((a, b) => (SOURCE_SLOT[a.source] ?? 9) - (SOURCE_SLOT[b.source] ?? 9)).map((s) => ({ name: src(s.source), value: s.added, color: sourceColor(s.source) }));
  return (
    <ChartCard title={t("w.sources.title")} description={t("w.sources.body", { count: total })} file="candidate-sources" rows={{ head: [t("source"), t("addedHead")], body: data.sources.map((s) => [src(s.source), s.added]) }}>
      {total === 0 ? <Empty text={t("noCandidates")} /> : <Donut data={slices} total={total.toLocaleString()} unit={t("candidatesUnit")} format={(v) => t("candidates", { count: v })} />}
    </ChartCard>
  );
}

export function ConversionWidget({ data }: { data: Data }) {
  const t = useTranslations("dashboards");
  const src = useTranslations("candidates.source");
  const { num } = useFmt();
  const rows = data.sources.map((s) => ({ ...s, rate: s.added ? (s.hired / s.added) * 100 : 0 })).sort((a, b) => b.rate - a.rate);
  const max = Math.max(1, ...rows.map((r) => r.rate));
  return (
    <ChartCard title={t("w.conversion.title")} description={t("w.conversion.body")} file="hires-by-source" rows={{ head: [t("source"), t("addedHead"), t("hires"), t("per100")], body: rows.map((r) => [src(r.source), r.added, r.hired, num.format(r.rate)]) }}>
      {rows.length === 0 ? <Empty text={t("noCandidates")} /> : (
        <ul className="grid gap-2.5">
          {rows.map((r) => (
            <li key={r.source} className="grid gap-1">
              <div className="flex items-baseline gap-2 text-sm">
                <span className="min-w-0 flex-1 truncate font-medium">{src(r.source)}</span>
                <span className="font-semibold tabular-nums">{num.format(r.rate)}</span>
                <span className="text-xs text-muted-foreground tabular-nums">{t("hiredOf", { hired: r.hired, added: r.added })}</span>
              </div>
              <div className="h-2 rounded-full bg-surface-subtle">
                <div className="h-full rounded-full" style={{ width: `${Math.max(1, (r.rate / max) * 100)}%`, background: sourceColor(r.source) }} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </ChartCard>
  );
}

export function ScoresWidget({ data }: { data: Data }) {
  const t = useTranslations("dashboards");
  const total = data.scores.reduce((a, b) => a + b, 0);
  const bands = [["weak", 4], ["partial", 2], ["good", 2], ["strong", 2]] as const;
  return (
    <ChartCard title={t("w.scores.title")} description={t("w.scores.body")} file="match-scores" rows={{ head: [t("score"), t("candidatesHead")], body: data.scores.map((n, i) => [`${i * 10}–${i === 9 ? 100 : i * 10 + 9}`, n]) }}>
      {total === 0 ? <Empty text={t("noCandidates")} /> : (
        <div className="grid gap-2">
          <Columns data={data.scores.map((n, i) => ({ name: String(i * 10), value: n }))} format={(v) => t("candidates", { count: v })} />
          <div className="flex ps-6 text-center text-xs text-muted-foreground" aria-hidden>
            {bands.map(([b, w]) => <div key={b} className="mx-0.5 border-t border-border-control pt-1" style={{ flex: w }}>{t(`bands.${b}`)}</div>)}
          </div>
          <p className="text-xs font-medium text-muted-foreground">{t("strongCount", { count: data.scores[8] + data.scores[9] })}</p>
        </div>
      )}
    </ChartCard>
  );
}

export function WaitsWidget({ data }: { data: Data }) {
  const t = useTranslations("dashboards");
  const types = useTranslations("processes.types");
  const { num } = useFmt();
  const jobs = live(data.jobs).sort((a, b) => b.active - a.active).slice(0, 8);
  const max = Math.max(1, ...jobs.flatMap((j) => j.waits.map((w) => w.avg_days ?? 0)));
  const late = jobs.reduce((a, j) => a + j.waits.filter((w) => w.overdue).length, 0);
  return (
    <ChartCard title={t("w.waits.title")} description={t("w.waits.body")} file="waits">
      {jobs.length === 0 ? <Empty text={t("noOpenJobs")} /> : (
        <div className="grid gap-3">
          <div className="relative overflow-x-auto">
            <table className="w-full min-w-[36rem] border-separate border-spacing-1 text-sm">
              <thead>
                <tr>
                  <th scope="col" className="text-start text-xs font-medium text-muted-foreground">{t("job")}</th>
                  {WAIT_TYPES.map((ty) => <th key={ty} scope="col" className="text-center text-xs font-medium text-muted-foreground">{types(ty)}</th>)}
                </tr>
              </thead>
              <tbody>
                {jobs.map((j) => (
                  <tr key={j.job_id}>
                    <th scope="row" className="max-w-44 truncate pe-2 text-start font-medium">{j.title}</th>
                    {WAIT_TYPES.map((ty) => {
                      const w = j.waits.find((x) => x.type === ty);
                      const v = w?.avg_days;
                      return (
                        <td key={ty} className="h-10 rounded-sm px-1 text-center whitespace-nowrap tabular-nums" style={v == null ? undefined : heat(v / max)}>
                          <span className="inline-flex items-center gap-1">
                            {v == null ? <span className="text-muted-foreground">–</span> : t("days", { n: num.format(v) })}
                            {!!w?.overdue && (
                              <span className="inline-flex items-center gap-0.5 rounded-xs bg-warning-soft px-1 text-xs font-semibold text-warning" title={t("lateTip", { count: w.overdue })}>
                                <TriangleAlertIcon className="size-3" aria-hidden />
                                <span className="sr-only">{t("lateTip", { count: w.overdue })}</span>
                                <span aria-hidden>{w.overdue}</span>
                              </span>
                            )}
                          </span>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-muted-foreground">
            <span className="flex items-center gap-2" aria-hidden>
              {t("days", { n: 0 })}
              <span className="flex h-2 w-28 overflow-hidden rounded-xs">{[0, 0.2, 0.4, 0.6, 0.8, 1].map((x) => <span key={x} className="flex-1" style={{ background: heat(x).background }} />)}</span>
              {t("days", { n: num.format(max) })}
            </span>
            <span>{t("waitKey")}</span>
            {late > 0 && <span className="flex items-center gap-1 font-medium text-warning"><TriangleAlertIcon className="size-3.5" aria-hidden />{t("lateKey")}</span>}
          </div>
        </div>
      )}
    </ChartCard>
  );
}

export function TeamWidget({ data }: { data: Data }) {
  const t = useTranslations("dashboards");
  const series = [{ key: "added", name: t("added"), color: SLOT[0] }, { key: "moved", name: t("moved"), color: SLOT[1] }, { key: "hired", name: t("hires"), color: SLOT[2] }] as const;
  const people = data.people.slice(0, 8);
  const max = Math.max(1, ...people.flatMap((p) => [p.added, p.moved, p.hired]));
  return (
    <ChartCard title={t("w.team.title")} description={t("w.team.body")} file="team-activity" rows={{ head: [t("person"), t("added"), t("moved"), t("hires")], body: data.people.map((p) => [p.name, p.added, p.moved, p.hired]) }}>
      {people.length === 0 ? <Empty text={t("noActivity")} /> : (
        <div className="grid gap-3">
          <Legend items={series.map((s) => ({ name: s.name, color: s.color }))} />
          <ul className="grid gap-3">
            {people.map((p) => (
              <li key={p.user_id} className="grid grid-cols-[7.5rem_1fr] items-center gap-3">
                <span className="truncate text-sm font-medium">{p.name}</span>
                <div className="grid gap-0.5">
                  {series.map((s) => (
                    <div key={s.key} className="flex items-center gap-1.5">
                      <div className="h-2 rounded-full" style={{ width: `${Math.max(1, (p[s.key] / max) * 85)}%`, background: s.color }} />
                      <span className="text-xs text-muted-foreground tabular-nums">{p[s.key]}</span>
                    </div>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </ChartCard>
  );
}

export function JobsWidget({ data }: { data: Data }) {
  const t = useTranslations("dashboards");
  const status = useTranslations("jobs.status");
  const [all, setAll] = useState(false);
  const open = live(data.jobs);
  const rows = all ? open : open.slice(0, 6);
  return (
    <ChartCard title={t("w.jobs.title")} description={t("w.jobs.body")} file="jobs">
      {open.length === 0 ? <Empty text={t("noOpenJobs")} /> : (
        <div className="grid gap-2">
          <div className="-mx-4 overflow-x-auto">
            <table className="w-full min-w-[36rem] text-sm">
              <thead className="bg-surface-subtle text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="h-9 px-4 text-start font-medium">{t("job")}</th>
                  <th scope="col" className="h-9 px-3 text-end font-medium">{t("daysOpen")}</th>
                  <th scope="col" className="h-9 px-3 text-start font-medium">{t("filledHead")}</th>
                  <th scope="col" className="h-9 px-3 text-end font-medium">{t("activeHead")}</th>
                  <th scope="col" className="h-9 px-4 text-end font-medium">{t("overdueHead")}</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {rows.map((j) => (
                  <tr key={j.job_id}>
                    <th scope="row" className="px-4 py-2.5 text-start font-medium">
                      <Link href={`/jobs/${j.job_id}?tab=dashboard`} className="underline-offset-2 hover:underline">{j.title}</Link>
                      {j.status !== "open" && <span className="ms-2 text-xs font-normal text-muted-foreground">{status(j.status)}</span>}
                    </th>
                    <td className="px-3 py-2.5 text-end tabular-nums">{j.days_open}</td>
                    <td className="px-3 py-2.5">
                      <div className="flex items-center gap-2">
                        <div className="h-1.5 w-16 rounded-full bg-surface-subtle"><div className="h-full rounded-full bg-chart-1" style={{ width: `${Math.min(100, (j.hired / j.openings) * 100)}%` }} /></div>
                        <span className="text-xs tabular-nums">{t("ofOpenings", { hired: j.hired, openings: j.openings })}</span>
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-end tabular-nums">{j.active}</td>
                    <td className="px-4 py-2.5 text-end tabular-nums">
                      {j.overdue ? <span className="inline-flex items-center gap-1 font-medium text-warning"><TriangleAlertIcon className="size-3.5" aria-hidden />{j.overdue}</span> : <span className="text-muted-foreground">0</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {open.length > 6 && <Button variant="ghost" size="sm" className="justify-self-start" onClick={() => setAll(!all)}>{all ? t("showFewer") : t("showAll", { count: open.length })}</Button>}
        </div>
      )}
    </ChartCard>
  );
}

export function BankWidget({ data }: { data: Data }) {
  const t = useTranslations("dashboards");
  const { label, pct } = useFmt();
  const rows = data.bank_trend.map((p) => ({ label: label(p.start, data.unit), value: p.total, added: p.added }));
  return (
    <ChartCard title={t("w.bank.title")} description={t("w.bank.body", { total: data.bank.total.toLocaleString(), added: data.bank.added, fresh: data.bank.total ? pct.format(data.bank.fresh / data.bank.total) : "–" })} file="talent-bank" rows={{ head: [t("when"), t("addedHead"), t("heldHead")], body: rows.map((r) => [r.label, r.added, r.value]) }}>
      {rows.length < 2 ? <Empty text={t("noBank")} /> : <AreaTrend data={rows} name={t("heldHead")} />}
    </ChartCard>
  );
}

export function SourcingWidget({ data }: { data: Data }) {
  const t = useTranslations("dashboards");
  const { pct } = useFmt();
  const s = data.sourcing;
  return (
    <ChartCard title={t("sourcing")} description={t("w.sourcing.body")} file="sourcing" rows={{ head: [t("runs"), t("found"), t("accepted")], body: [[s.runs, s.found, s.accepted]] }}>
      <div className="grid gap-3">
        <dl className="grid grid-cols-3 gap-3">
          {([["runs", s.runs], ["found", s.found], ["accepted", s.accepted]] as const).map(([k, v]) => (
            <div key={k}><dt className="text-xs text-muted-foreground">{t(k)}</dt><dd className="text-xl font-semibold tabular-nums">{v}</dd></div>
          ))}
        </dl>
        {s.found > 0 && <div className="h-2 rounded-full bg-surface-subtle"><div className="h-full rounded-full bg-chart-1" style={{ width: `${(s.accepted / s.found) * 100}%` }} /></div>}
        <p className="text-xs text-muted-foreground">{s.found ? t("acceptRate", { rate: pct.format(s.accepted / s.found) }) : s.runs ? t("noneFound") : t("noRuns")}</p>
      </div>
    </ChartCard>
  );
}

// Every job side by side (an event's jobs, say): pipeline, conversion, fill rate, age.
export function CompareWidget({ data }: { data: Data }) {
  const t = useTranslations("dashboards");
  const status = useTranslations("jobs.status");
  const { pct } = useFmt();
  const rows = [...data.jobs].sort((a, b) => a.title.localeCompare(b.title));
  const rate = (a: number, b: number) => (b ? pct.format(a / b) : "–");
  return (
    <ChartCard title={t("w.compare.title")} description={t("w.compare.body")} file="job-comparison" rows={{ head: [t("job"), t("statusHead"), t("activeHead"), t("addedHead"), t("hires"), t("conversionHead"), t("openingsHead"), t("daysOpen")], body: rows.map((j) => [j.title, status(j.status), j.active, j.added, j.hired, rate(j.hired, j.added), j.openings, j.days_open]) }}>
      {rows.length === 0 ? <Empty text={t("noJobs")} /> : (
        <div className="-mx-4 overflow-x-auto">
          <table className="w-full min-w-[40rem] text-sm">
            <thead className="bg-surface-subtle text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="h-9 px-4 text-start font-medium">{t("job")}</th>
                <th scope="col" className="h-9 px-3 text-end font-medium">{t("activeHead")}</th>
                <th scope="col" className="h-9 px-3 text-end font-medium">{t("conversionHead")}</th>
                <th scope="col" className="h-9 px-3 text-start font-medium">{t("filledHead")}</th>
                <th scope="col" className="h-9 px-4 text-end font-medium">{t("daysOpen")}</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {rows.map((j) => (
                <tr key={j.job_id}>
                  <th scope="row" className="px-4 py-2.5 text-start font-medium">
                    <Link href={`/jobs/${j.job_id}?tab=dashboard`} className="underline-offset-2 hover:underline">{j.title}</Link>
                    {j.status !== "open" && <span className="ms-2 text-xs font-normal text-muted-foreground">{status(j.status)}</span>}
                  </th>
                  <td className="px-3 py-2.5 text-end tabular-nums">{j.active}</td>
                  <td className="px-3 py-2.5 text-end tabular-nums">
                    {rate(j.hired, j.added)}
                    <span className="block text-xs text-muted-foreground">{t("hiredOf", { hired: j.hired, added: j.added })}</span>
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="flex items-center gap-2">
                      <div className="h-1.5 w-16 rounded-full bg-surface-subtle"><div className="h-full rounded-full bg-chart-1" style={{ width: `${Math.min(100, (j.hired / j.openings) * 100)}%` }} /></div>
                      <span className="text-xs tabular-nums">{t("ofOpenings", { hired: j.hired, openings: j.openings })}</span>
                    </div>
                  </td>
                  <td className="px-4 py-2.5 text-end tabular-nums">{j.days_open}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </ChartCard>
  );
}

function Bars({ title, rows }: { title: string; rows: Data["places"] }) {
  const t = useTranslations("dashboards");
  const max = Math.max(1, ...rows.map((r) => r.active));
  return (
    <section className="grid content-start gap-2.5" aria-label={title}>
      <h3 className="text-xs font-medium text-muted-foreground">{title}</h3>
      {rows.length === 0 ? <p className="text-sm text-muted-foreground">{t("noPlaces")}</p> : (
        <ul className="grid gap-2.5">
          {rows.slice(0, 8).map((r) => (
            <li key={r.id} className="grid gap-1">
              <div className="flex items-baseline gap-2 text-sm">
                <span className="min-w-0 flex-1 truncate font-medium">{r.name || "–"}</span>
                <span className="font-semibold tabular-nums">{r.active}</span>
                <span className="text-xs text-muted-foreground tabular-nums">{t("whereHint", { jobs: r.jobs, hired: r.hired })}</span>
              </div>
              <div className="h-2 rounded-full bg-surface-subtle"><div className="h-full rounded-full bg-chart-1" style={{ width: `${Math.max(1, (r.active / max) * 100)}%` }} /></div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function WhereWidget({ data }: { data: Data }) {
  const t = useTranslations("dashboards");
  const table = (kind: string, rows: Data["places"]) => rows.map((r) => [kind, r.name, r.jobs, r.active, r.hired]);
  return (
    <ChartCard title={t("w.where.title")} description={t("w.where.body")} file="locations-and-units" rows={{ head: [t("groupHead"), t("nameHead"), t("jobsHead"), t("activeHead"), t("hires")], body: [...table(t("byPlace"), data.places), ...table(t("byUnit"), data.units)] }}>
      <div className="grid gap-5 sm:grid-cols-2">
        <Bars title={t("byPlace")} rows={data.places} />
        <Bars title={t("byUnit")} rows={data.units} />
      </div>
    </ChartCard>
  );
}

export function DueWidget({ data }: { data: Data }) {
  const t = useTranslations("dashboards");
  const h = useTranslations("home");
  const locale = useLocale();
  const when = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" });
  return (
    <ChartCard title={t("w.due.title")} description={t("w.due.body")} file="needs-action">
      {data.due.length === 0 ? <Empty text={h("nothingDue")} /> : (
        <ul className="-mx-4 divide-y">
          {data.due.map((d) => (
            <li key={`${d.job_id}-${d.candidate_id}`}>
              <Link href={`/candidates/${d.candidate_id}`} className="flex min-h-11 flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-2.5 hover:bg-surface-subtle">
                <span>
                  <span className="font-medium">{d.candidate_name}</span>
                  <span className="block text-xs text-muted-foreground">{h("inStage", { stage: d.stage_name, job: d.job_title })}</span>
                </span>
                <span className={d.overdue ? "flex items-center gap-1.5 text-xs font-medium text-warning" : "flex items-center gap-1.5 text-xs text-muted-foreground"}>
                  {d.overdue ? <TriangleAlertIcon className="size-3.5" aria-hidden /> : <ClockIcon className="size-3.5" aria-hidden />}
                  {h(d.overdue ? "overdueSince" : "dueAt", { when: when.format(new Date(d.due_at)) })}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </ChartCard>
  );
}

export const WIDGETS: Record<WidgetId, (p: { data: Data }) => React.ReactNode> = {
  kpis: Kpis, funnel: FunnelWidget, trend: TrendWidget, sources: SourcesWidget, conversion: ConversionWidget,
  scores: ScoresWidget, waits: WaitsWidget, team: TeamWidget, jobs: JobsWidget, bank: BankWidget, sourcing: SourcingWidget,
  compare: CompareWidget, where: WhereWidget, due: DueWidget,
};
export const WIDGET_IDS = Object.keys(WIDGETS) as WidgetId[];
