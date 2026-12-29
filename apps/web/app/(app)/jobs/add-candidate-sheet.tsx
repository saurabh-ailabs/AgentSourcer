"use client";

import { useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { CircleAlertIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { Field } from "@/components/form";
import { FormSheet } from "@/components/form-sheet";
import { placeLabel } from "@/components/location-fields";
import { MultiPicker, type Option } from "@/components/search-picker";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";

type Entry = Schemas["JobCandidate"];
type Duplicate = Schemas["Duplicate"];
const EMPTY = { full_name: "", email: "", phone: "", current_title: "", current_company: "", experience: "", links: "", note: "" };

// Add someone by hand (PRD §6.4). Before a new person is created the API checks for
// duplicates; if it finds any, the recruiter picks the existing candidate or, for a similar
// name only, adds them as a different person. Nothing is ever duplicated silently.
export function AddCandidateSheet({ jobId, onClose, onAdded }: { jobId: string; onClose: () => void; onAdded: (e: Entry) => void }) {
  const t = useTranslations("candidates");
  const f = useTranslations("form");
  const locale = useLocale();
  const [draft, setDraft] = useState(EMPTY);
  const [place, setPlace] = useState<Option[]>([]);
  const [error, setError] = useState<string>();
  const [dupes, setDupes] = useState<Duplicate[]>([]);
  const [pending, setPending] = useState(false);
  const set = (patch: Partial<typeof EMPTY>) => {
    setDraft((d) => ({ ...d, ...patch }));
    setDupes([]); // the details changed, so check again on the next add
  };
  const exact = dupes.some((d) => d.reason !== "name");

  const candidate = (): Schemas["CandidateIn"] => ({
    full_name: draft.full_name.trim(),
    email: draft.email.trim() || null,
    phone: draft.phone.trim() || null,
    current_title: draft.current_title.trim() || null,
    current_company: draft.current_company.trim() || null,
    location_id: place[0] ? Number(place[0].id) : null,
    experience_years: draft.experience === "" ? null : Number(draft.experience),
    links: draft.links.split(/[\s,]+/).filter(Boolean),
  });

  async function send(body: Schemas["AddCandidate"]) {
    setPending(true);
    try {
      const { data, error: err, response } = await api.POST("/jobs/{job_id}/candidates", { params: { path: { job_id: jobId } }, body });
      if (data) {
        onAdded(data);
        toast.success(t("added", { name: data.candidate.full_name }));
        return onClose();
      }
      const detail = (err as { detail?: unknown } | undefined)?.detail;
      if (detail === "duplicate" && body.candidate) {
        setDupes((await api.POST("/candidates/duplicates", { body: body.candidate })).data ?? []);
        return;
      }
      setError(t(response.status === 422 ? "errors.invalid" : typeof detail === "string" && t.has(`errors.${detail}` as "errors.generic") ? (`errors.${detail}` as "errors.generic") : "errors.generic"));
    } finally {
      setPending(false);
    }
  }

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(undefined);
    if (!draft.full_name.trim()) return setError(f("required"));
    void send({ candidate: candidate(), keep_separate: dupes.length > 0 && !exact, note: draft.note || null });
  }

  const searchPlaces = async (q: string) =>
    ((await api.GET("/places", { params: { query: { q } } })).data ?? []).map((x) => ({ id: String(x.id), label: placeLabel(x, locale), detail: x.timezone }));

  return (
    <FormSheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={t("addTitle")}
      description={t("addBody")}
      submitLabel={dupes.length > 0 && !exact ? t("addAsNew") : t("add")}
      pending={pending}
      onSubmit={submit}
    >
      {dupes.length > 0 && (
        <div role="alert" className="grid gap-3 rounded-lg border border-warning bg-warning-soft p-4">
          <p className="flex items-start gap-2 text-sm font-medium">
            <CircleAlertIcon className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
            {exact ? t("dupe.exact") : t("dupe.maybe")}
          </p>
          <ul className="grid gap-2">
            {dupes.map((d) => (
              <li key={d.candidate_id} className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-surface p-3">
                <span className="min-w-0">
                  <span className="block text-sm font-medium break-words">{d.full_name}</span>
                  <span className="block text-xs break-words text-muted-foreground">
                    {[d.current_title, d.current_company].filter(Boolean).join(" · ")}
                    {(d.current_title || d.current_company) && " · "}
                    {t(`dupe.reason.${d.reason}`)}
                  </span>
                </span>
                <Button type="button" variant="secondary" size="sm" disabled={pending} onClick={() => void send({ existing_id: d.candidate_id, keep_separate: false, note: draft.note || null })}>
                  {t("dupe.useExisting")}
                </Button>
              </li>
            ))}
          </ul>
          {!exact && <p className="text-xs text-muted-foreground">{t("dupe.orNew")}</p>}
        </div>
      )}
      <Field id="cand-name" label={t("fields.name")} autoComplete="off" maxLength={200} value={draft.full_name} onChange={(e) => set({ full_name: e.target.value })} error={error} />
      <div className="grid gap-5 sm:grid-cols-2">
        <Field id="cand-email" label={t("fields.email")} type="email" autoComplete="off" value={draft.email} onChange={(e) => set({ email: e.target.value })} />
        <Field id="cand-phone" label={t("fields.phone")} type="tel" autoComplete="off" placeholder="+91 98765 43210" value={draft.phone} onChange={(e) => set({ phone: e.target.value })} />
        <Field id="cand-title" label={t("fields.title")} maxLength={200} value={draft.current_title} onChange={(e) => set({ current_title: e.target.value })} />
        <Field id="cand-company" label={t("fields.company")} maxLength={200} value={draft.current_company} onChange={(e) => set({ current_company: e.target.value })} />
      </div>
      <div className="grid gap-5 sm:grid-cols-2">
        <MultiPicker id="cand-place" label={t("fields.location")} placeholder={t("fields.locationPlaceholder")} values={place} onChange={(v) => { setPlace(v); setDupes([]); }} search={searchPlaces} max={1} />
        <Field id="cand-exp" label={t("fields.experience")} type="number" inputMode="decimal" min={0} max={70} step={0.5} value={draft.experience} onChange={(e) => set({ experience: e.target.value })} />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="cand-links">{t("fields.links")}</Label>
        <Textarea id="cand-links" rows={2} aria-describedby="cand-links-hint" value={draft.links} onChange={(e) => set({ links: e.target.value })} placeholder="linkedin.com/in/…" />
        <p id="cand-links-hint" className="text-xs text-muted-foreground">{t("fields.linksHint")}</p>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="cand-note">{t("fields.note")}</Label>
        <Textarea id="cand-note" rows={3} maxLength={5000} value={draft.note} onChange={(e) => setDraft((d) => ({ ...d, note: e.target.value }))} />
      </div>
    </FormSheet>
  );
}
