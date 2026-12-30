"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { Loader2Icon, LockIcon, SlidersHorizontalIcon, XIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { ChartCard, HBars } from "@/components/chart";
import { EmptyState } from "@/components/empty-state";
import { FormSheet } from "@/components/form-sheet";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";

type Data = Schemas["WorkspaceDashboard"];
type Option = { id: string; name: string };
type Scope = { bu_id?: string; team_id?: string; owner_id?: string };
const RANGES = ["30", "90", "365", "all"] as const;
type Range = (typeof RANGES)[number];

// Dashboards (PRD §11.3): how hiring is going across the jobs this person can see, narrowed by
// business unit, team and owner. Times and counts cover the chosen range.
export function WorkspaceDashboard({ allowed, units, teams, people }: { allowed: boolean; units: Option[]; teams: Option[]; people: Option[] }) {
  const t = useTranslations("dashboards");
  const src = useTranslations("candidates.source");
  const locale = useLocale();
  const [range, setRange] = useState<Range>("90");
  const [scope, setScope] = useState<Scope>({});
  const [sheet, setSheet] = useState(false);
  const [data, setData] = useState<Data | null>(null);

  useEffect(() => {
    if (!allowed) return;
    const since = range === "all" ? undefined : new Date(Date.now() - Number(range) * 86_400_000).toISOString();
    let live = true;
    void api.GET("/dashboards/workspace", { params: { query: { since, ...scope } } }).then(({ data: d }) => {
      if (live) setData(d ?? null);
    });
    return () => {
      live = false;
    };
  }, [allowed, range, scope]);

  if (!allowed) return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;
  const pct = new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 0 });
  const num = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 });
  const days = (v: number | null | undefined) => (v == null ? "–" : t("days", { n: num.format(v) }));
  const nameOf = (list: Option[], id?: string) => list.find((o) => o.id === id)?.name ?? "";
  const chips = (
    [
      ["bu_id", units],
      ["team_id", teams],
      ["owner_id", people],
    ] as const
  )
    .filter(([key]) => scope[key])
    .map(([key, list]) => ({ key, label: t(`chip.${key}`, { name: nameOf(list, scope[key]) }) }));

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="grid gap-1.5">
          <Label htmlFor="ws-range">{t("range")}</Label>
          <Select id="ws-range" value={range} onChange={(e) => { setData(null); setRange(e.target.value as Range); }} className="w-44">
            {RANGES.map((r) => <option key={r} value={r}>{t(`ranges.${r}`)}</option>)}
          </Select>
        </div>
        <Button variant="secondary" onClick={() => setSheet(true)} aria-haspopup="dialog">
          <SlidersHorizontalIcon aria-hidden />
          {t("filters")}
        </Button>
        {chips.length > 0 && (
          <ul aria-label={t("activeFilters")} className="flex flex-wrap items-center gap-2">
            {chips.map((ch) => (
              <li key={ch.key}>
                <button type="button" onClick={() => { setData(null); setScope({ ...scope, [ch.key]: undefined }); }} aria-label={t("removeFilter", { name: ch.label })} className="flex h-8 items-center gap-1 rounded-full border bg-surface ps-3 pe-2 text-xs transition-colors duration-(--duration-fast) ease-standard hover:bg-surface-subtle pointer-coarse:h-11">
                  {ch.label}
                  <XIcon className="size-3.5 text-muted-foreground" aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {!data ? (
        <div className="flex justify-center py-16" role="status">
          <Loader2Icon className="size-5 animate-spin text-muted-foreground" aria-hidden />
          <span className="sr-only">{t("loading")}</span>
        </div>
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-3 lg:grid-cols-3">
            <Stat label={t("openJobs")} value={String(data.open_jobs)} hint={t("onHold", { count: data.on_hold_jobs })} />
            <Stat label={t("timeToFill")} value={days(data.time_to_fill_days)} hint={t("filled", { count: data.filled_jobs })} />
            <Stat label={t("hires")} value={String(data.hires)} hint={t("timeToHire", { value: days(data.time_to_hire_days) })} />
            <Stat label={t("offerAcceptance")} value={data.offer_acceptance == null ? "–" : pct.format(data.offer_acceptance)} hint={t("offers", { count: data.offers })} />
            <Stat label={t("activeCandidates")} value={String(data.health.active)} hint={t("overdue", { count: data.health.overdue })} warn={data.health.overdue > 0} />
            <Stat label={t("bank")} value={String(data.bank.total)} hint={t("bankHint", { added: data.bank.added, fresh: data.bank.total ? pct.format(data.bank.fresh / data.bank.total) : "–" })} />
          </dl>

          <div className="grid gap-4 lg:grid-cols-2">
            <ChartCard title={t("hiresBySource")} file="hires-by-source" rows={{ head: [t("source"), t("hires")], body: data.hires_by_source.map((h) => [src(h.source), h.hired]) }}>
              {data.hires_by_source.length ? (
                <HBars data={data.hires_by_source.map((h) => ({ name: src(h.source), value: h.hired, label: String(h.hired) }))} format={(v) => t("hiresTip", { count: v })} />
              ) : (
                <p className="py-8 text-center text-sm text-muted-foreground">{t("noHires")}</p>
              )}
            </ChartCard>

            <section className="grid content-start gap-3 rounded-lg border bg-surface p-4">
              <h3 className="text-sm font-semibold">{t("sourcing")}</h3>
              <dl className="grid grid-cols-3 gap-3">
                <Mini label={t("runs")} value={data.sourcing.runs} />
                <Mini label={t("found")} value={data.sourcing.found} />
                <Mini label={t("accepted")} value={data.sourcing.accepted} />
              </dl>
              <p className="text-xs text-muted-foreground">{data.sourcing.found ? t("acceptRate", { rate: pct.format(data.sourcing.accepted / data.sourcing.found) }) : data.sourcing.runs ? t("noneFound") : t("noRuns")}</p>
            </section>
          </div>

          <section className="overflow-hidden rounded-lg border bg-surface">
            <h3 className="border-b px-4 py-3 text-sm font-semibold">{t("people")}</h3>
            {data.people.length === 0 ? (
              <p className="px-4 py-6 text-sm text-muted-foreground">{t("noActivity")}</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-surface-subtle text-xs text-muted-foreground">
                    <tr>
                      <th scope="col" className="h-9 px-4 text-start font-medium">{t("person")}</th>
                      <th scope="col" className="h-9 px-4 text-end font-medium">{t("added")}</th>
                      <th scope="col" className="h-9 px-4 text-end font-medium">{t("moved")}</th>
                      <th scope="col" className="h-9 px-4 text-end font-medium">{t("hires")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {data.people.map((p) => (
                      <tr key={p.user_id}>
                        <th scope="row" className="px-4 py-2.5 text-start font-medium">{p.name}</th>
                        <td className="px-4 py-2.5 text-end tabular-nums">{p.added}</td>
                        <td className="px-4 py-2.5 text-end tabular-nums">{p.moved}</td>
                        <td className="px-4 py-2.5 text-end tabular-nums">{p.hired}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      {sheet && <ScopeSheet scope={scope} units={units} teams={teams} people={people} onClose={() => setSheet(false)} onApply={(s) => { setSheet(false); setData(null); setScope(s); }} />}
    </div>
  );
}

function Stat({ label, value, hint, warn = false }: { label: string; value: string; hint?: string; warn?: boolean }) {
  return (
    <div className="rounded-lg border bg-surface p-4">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-2xl font-semibold tabular-nums">{value}</dd>
      {hint && <dd className={warn ? "mt-0.5 text-xs font-medium text-warning" : "mt-0.5 text-xs text-muted-foreground"}>{hint}</dd>}
    </div>
  );
}

function Mini({ label, value }: { label: string; value: number }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-xl font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

function ScopeSheet({ scope, units, teams, people, onClose, onApply }: { scope: Scope; units: Option[]; teams: Option[]; people: Option[]; onClose: () => void; onApply: (s: Scope) => void }) {
  const t = useTranslations("dashboards");
  const [s, setS] = useState(scope);
  const field = (key: keyof Scope, label: string, any: string, list: Option[]) => (
    <div className="grid gap-1.5">
      <Label htmlFor={`ws-${key}`}>{label}</Label>
      <Select id={`ws-${key}`} value={s[key] ?? ""} onChange={(e) => setS({ ...s, [key]: e.target.value || undefined })}>
        <option value="">{any}</option>
        {list.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
      </Select>
    </div>
  );
  return (
    <FormSheet open onOpenChange={(v) => !v && onClose()} title={t("filters")} submitLabel={t("apply")} pending={false} onSubmit={(e) => { e.preventDefault(); onApply(s); }}>
      <div className="grid gap-4">
        {field("bu_id", t("unit"), t("anyUnit"), units)}
        {field("team_id", t("team"), t("anyTeam"), teams)}
        {field("owner_id", t("owner"), t("anyOwner"), people)}
      </div>
    </FormSheet>
  );
}
