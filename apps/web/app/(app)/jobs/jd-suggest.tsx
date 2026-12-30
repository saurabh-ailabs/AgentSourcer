"use client";

import { useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { Loader2Icon, SparklesIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { placeLabel } from "@/components/location-fields";
import type { Option } from "@/components/search-picker";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { Fairness } from "./job-sourcing";
import type { Draft } from "./job-form";

type Suggestions = Schemas["JdSuggestions"];
type Row = { key: string; label: string; value: string; replaces: string | null; change: (d: Draft) => Partial<Draft> };

const str = (n: number | null) => (n === null ? "" : String(n));
const same = (a: Option, b: Option) => a.id === b.id;
// New options join the end of the list; ones already there stay once.
const add = (list: Option[], more: Option[], max: number) => [...list, ...more.filter((m) => !list.some((x) => same(x, m)))].slice(0, max);

// The description read into job-form suggestions (SOURCING_AI_SPEC §3). Nothing is saved: the
// recruiter ticks what goes into the form, then saves the job as usual.
export function JdSuggest({ draft, onApply }: { draft: Draft; onApply: (fn: (d: Draft) => Draft) => void }) {
  const t = useTranslations("jobs.fromDescription");
  const f = useTranslations("jobs.fields");
  const j = useTranslations("jobs");
  const locale = useLocale();
  const [busy, setBusy] = useState(false);
  const [rows, setRows] = useState<Row[] | null>(null);
  const [got, setGot] = useState<Suggestions | null>(null);
  const [off, setOff] = useState<Set<string>>(new Set());

  function rowsOf(s: Suggestions, d: Draft): Row[] {
    const out: Row[] = [];
    const tagsOf = (xs: string[]) => xs.map((x) => ({ id: x, label: x }));
    const list = (o: Option[]) => o.map((x) => x.label).join(", ");
    if (s.title && s.title !== d.title.trim()) out.push({ key: "title", label: f("title"), value: s.title, replaces: d.title.trim() || null, change: () => ({ title: s.title!, title_id: null }) });
    const lo = s.experience_min;
    const hi = s.experience_max;
    if (lo !== null || hi !== null) {
      const value = lo !== null && hi !== null ? t("yearsRange", { min: lo, max: hi }) : lo !== null ? t("yearsMin", { min: lo }) : t("yearsMax", { max: hi! });
      const had = d.exp_min || d.exp_max ? t("yearsRange", { min: d.exp_min || "0", max: d.exp_max || "…" }) : null;
      if (str(lo) !== d.exp_min || str(hi) !== d.exp_max) out.push({ key: "experience", label: t("experience"), value, replaces: had, change: () => ({ ...(lo !== null && { exp_min: str(lo) }), ...(hi !== null && { exp_max: str(hi) }) }) });
    }
    if (s.work_mode && s.work_mode !== d.work_mode) out.push({ key: "mode", label: f("workMode"), value: j(`workMode.${s.work_mode}`), replaces: d.work_mode ? j(`workMode.${d.work_mode}`) : null, change: () => ({ work_mode: s.work_mode! }) });
    const places = s.locations.map((p) => ({ id: String(p.id), label: placeLabel(p, locale) })).filter((p) => !d.locations.some((x) => same(x, p)));
    if (places.length) out.push({ key: "locations", label: f("locations"), value: list(places), replaces: null, change: (x) => ({ locations: add(x.locations, places, 20) }) });
    const must = s.must_have.map((k) => ({ id: k.id, label: k.label })).filter((k) => !d.must.some((x) => same(x, k)));
    if (must.length) out.push({ key: "must", label: f("must"), value: list(must), replaces: null, change: (x) => ({ must: add(x.must, must, 50), nice: x.nice.filter((n) => !must.some((m) => same(m, n))) }) });
    const nice = s.nice_to_have.map((k) => ({ id: k.id, label: k.label })).filter((k) => !d.must.some((x) => same(x, k)) && !d.nice.some((x) => same(x, k)));
    if (nice.length) out.push({ key: "nice", label: f("nice"), value: list(nice), replaces: null, change: (x) => ({ nice: add(x.nice, nice.filter((n) => !x.must.some((m) => same(m, n))), 50) }) });
    const education = tagsOf(s.education).filter((e) => !d.education.some((x) => same(x, e)));
    if (education.length) out.push({ key: "education", label: f("education"), value: list(education), replaces: null, change: (x) => ({ education: add(x.education, education, 20) }) });
    const certs = tagsOf(s.certifications).filter((e) => !d.certifications.some((x) => same(x, e)));
    if (certs.length) out.push({ key: "certs", label: f("certifications"), value: list(certs), replaces: null, change: (x) => ({ certifications: add(x.certifications, certs, 20) }) });
    return out;
  }

  async function run() {
    setBusy(true);
    const { data } = await api.POST("/jobs/parse-description", { body: { title: draft.title.trim(), description: draft.description.trim() } });
    setBusy(false);
    if (!data) return toast.error(t("failed"));
    const found = rowsOf(data, draft);
    setGot(data);
    setRows(found);
    // A suggestion that would overwrite something already filled in starts unticked.
    setOff(new Set(found.filter((r) => r.replaces).map((r) => r.key)));
  }

  function apply() {
    const chosen = (rows ?? []).filter((r) => !off.has(r.key));
    onApply((d) => chosen.reduce((acc, r) => ({ ...acc, ...r.change(acc) }), d));
    toast.success(t("applied", { count: chosen.length }));
    setRows(null);
    setGot(null);
  }

  const flip = (key: string) => setOff((o) => (o.has(key) ? new Set([...o].filter((k) => k !== key)) : new Set([...o, key])));
  const ready = draft.description.trim().length >= 20;

  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Button type="button" variant="ai" size="sm" disabled={busy || !ready} onClick={() => void run()} aria-describedby="jd-suggest-hint">
          {busy ? <Loader2Icon className="animate-spin" aria-hidden /> : <SparklesIcon aria-hidden />}
          {t("run")}
        </Button>
        <p id="jd-suggest-hint" className="text-xs text-muted-foreground">
          {ready ? t("hint") : t("needText")}
        </p>
      </div>
      {rows && got && (
        <section aria-label={t("title")} aria-live="polite" className="grid gap-3 rounded-lg border border-ai/30 bg-ai-soft p-3">
          <p className="text-sm">{got.ai_used ? t("byAi") : t("noAi")}</p>
          <Fairness flags={got.fairness_flags} />
          {rows.length ? (
            <ul className="grid gap-1">
              {rows.map((r) => (
                <li key={r.key}>
                  <label className="flex min-h-11 items-start gap-3 rounded-md px-1 py-2 text-sm">
                    <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-primary" checked={!off.has(r.key)} onChange={() => flip(r.key)} />
                    <span className="grid min-w-0 gap-0.5">
                      <span className="font-medium">{r.label}</span>
                      <span className="break-words">{r.value}</span>
                      {r.replaces && <span className="text-xs text-muted-foreground">{t("replaces", { value: r.replaces })}</span>}
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">{t("nothing")}</p>
          )}
          {got.unmatched.length > 0 && <p className="text-xs text-muted-foreground">{t("unmatched", { list: got.unmatched.join(", ") })}</p>}
          <div className="flex flex-wrap gap-2">
            {rows.length > 0 && (
              <Button type="button" size="sm" disabled={rows.every((r) => off.has(r.key))} onClick={apply}>
                {t("apply")}
              </Button>
            )}
            <Button type="button" size="sm" variant="ghost" onClick={() => setRows(null)}>
              {t("dismiss")}
            </Button>
          </div>
        </section>
      )}
    </div>
  );
}
