"use client";

import { useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { CircleAlertIcon, ExternalLinkIcon, FileTextIcon } from "lucide-react";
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
type Review = Schemas["ParseReview"];
const EMPTY = { full_name: "", email: "", phone: "", current_title: "", current_company: "", experience: "", links: "", note: "" };

function fromReview(r: Review): typeof EMPTY {
  const d = r.draft;
  return { ...EMPTY, full_name: d.full_name ?? "", email: d.email ?? "", phone: d.phone ?? "", current_title: d.current_title ?? "", current_company: d.current_company ?? "", experience: d.experience_years == null ? "" : String(d.experience_years), links: d.links.join("\n") };
}

// Add someone by hand (PRD §6.4), or check what a resume upload found (`review`): the same
// form, prefilled, with the fields parsing wasn't sure of marked. Before a new person is
// created the API checks for duplicates; if it finds any, the recruiter picks the existing
// candidate or, for a similar name only, adds them as a different person. Nothing is ever
// duplicated silently.
export function AddCandidateSheet({ jobId, review, onClose, onAdded }: { jobId: string; review?: Review; onClose: () => void; onAdded: (e: Entry) => void }) {
  const t = useTranslations("candidates");
  const f = useTranslations("form");
  const locale = useLocale();
  const [draft, setDraft] = useState(review ? fromReview(review) : EMPTY);
  const [place, setPlace] = useState<Option[]>(review?.draft.location ? [{ id: String(review.draft.location.id), label: placeLabel(review.draft.location, locale) }] : []);
  const [error, setError] = useState<string>();
  const [dupes, setDupes] = useState<Duplicate[]>(review?.duplicates ?? []);
  const low = new Set(review?.low ?? []);
  const check = (field: Schemas["ParseReview"]["low"][number]) => (low.has(field) ? t("review.check") : undefined);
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
      const { data, error: err, response } = review
        ? await api.POST("/resume-parses/{parse_id}/confirm", { params: { path: { parse_id: review.id } }, body })
        : await api.POST("/jobs/{job_id}/candidates", { params: { path: { job_id: jobId } }, body });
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
      title={review ? t("review.title") : t("addTitle")}
      description={review ? t("review.body", { file: review.filename }) : t("addBody")}
      submitLabel={dupes.length > 0 && !exact ? t("addAsNew") : t("add")}
      pending={pending}
      onSubmit={submit}
    >
      {review && (
        <a href={review.file_url} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-11 items-center gap-2 justify-self-start rounded-md border bg-surface px-3 text-sm font-medium hover:bg-surface-subtle md:min-h-9">
          <FileTextIcon className="size-4 shrink-0" aria-hidden />
          {t("review.openFile", { file: review.filename })}
          <ExternalLinkIcon className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />
        </a>
      )}
      {review && low.size > 0 && !low.has("ai") && (
        <p role="note" className="flex items-start gap-2 rounded-lg border border-warning bg-warning-soft p-3 text-sm">
          <CircleAlertIcon className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
          {t("review.unsureSummary", { count: [...low].filter((x) => x !== "history").length })}
        </p>
      )}
      {review && low.has("ai") && (
        <p role="note" className="flex items-start gap-2 rounded-lg bg-surface-subtle p-3 text-sm text-muted-foreground">
          <CircleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
          {t(`review.noAi.${review.error === "budget" ? "budget" : review.error === "no_key" ? "no_key" : "other"}`)}
        </p>
      )}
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
                  {(d.current_title || d.current_company) && <span className="block text-sm break-words text-muted-foreground">{[d.current_title, d.current_company].filter(Boolean).join(" · ")}</span>}
                  <span className="mt-1 inline-flex rounded-md border border-warning px-1.5 py-0.5 text-xs font-medium">{t(`dupe.reason.${d.reason}`)}</span>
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
      <Field id="cand-name" label={t("fields.name")} autoComplete="off" maxLength={200} value={draft.full_name} onChange={(e) => set({ full_name: e.target.value })} error={error} warn={check("full_name")} />
      <div className="grid items-start gap-5 sm:grid-cols-2">
        <Field id="cand-email" label={t("fields.email")} type="email" autoComplete="off" warn={check("contact")} value={draft.email} onChange={(e) => set({ email: e.target.value })} />
        <Field id="cand-phone" label={t("fields.phone")} type="tel" autoComplete="off" placeholder="+91 98765 43210" value={draft.phone} onChange={(e) => set({ phone: e.target.value })} />
        <Field id="cand-title" label={t("fields.title")} maxLength={200} warn={check("current_title")} value={draft.current_title} onChange={(e) => set({ current_title: e.target.value })} />
        <Field id="cand-company" label={t("fields.company")} maxLength={200} warn={check("current_company")} value={draft.current_company} onChange={(e) => set({ current_company: e.target.value })} />
      </div>
      <div className="grid items-start gap-5 sm:grid-cols-2">
        <div className="grid gap-1.5">
          <MultiPicker id="cand-place" label={t("fields.location")} placeholder={t("fields.locationPlaceholder")} values={place} onChange={(v) => { setPlace(v); setDupes([]); }} search={searchPlaces} max={1} />
          {check("location") && (
            <p className="flex items-center gap-1.5 text-small text-warning">
              <CircleAlertIcon className="size-4 shrink-0" aria-hidden />
              {check("location")}
            </p>
          )}
        </div>
        <Field id="cand-exp" label={t("fields.experience")} type="number" inputMode="decimal" min={0} max={70} step={0.5} value={draft.experience} onChange={(e) => set({ experience: e.target.value })} />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="cand-links">{t("fields.links")}</Label>
        <Textarea id="cand-links" rows={2} aria-describedby="cand-links-hint" value={draft.links} onChange={(e) => set({ links: e.target.value })} placeholder="linkedin.com/in/…" />
        <p id="cand-links-hint" className="text-xs text-muted-foreground">{t("fields.linksHint")}</p>
      </div>
      {review && <HistoryPreview history={review.history} unsure={low.has("history")} />}
      <div className="grid gap-1.5">
        <Label htmlFor="cand-note">{t("fields.note")}</Label>
        <Textarea id="cand-note" rows={3} maxLength={5000} value={draft.note} onChange={(e) => setDraft((d) => ({ ...d, note: e.target.value }))} />
      </div>
    </FormSheet>
  );
}

// What the resume's work history will add to the profile; read-only here.
function HistoryPreview({ history, unsure }: { history: Schemas["History"]; unsure: boolean }) {
  const t = useTranslations("candidates");
  if (!history.experiences.length && !history.skills.length) return null;
  return (
    <section aria-labelledby="review-history" className="grid gap-2 rounded-lg border p-3">
      <h3 id="review-history" className="text-sm font-medium">
        {t("review.history")}
      </h3>
      {unsure && (
        <p className="flex items-center gap-1.5 text-small text-warning">
          <CircleAlertIcon className="size-4 shrink-0" aria-hidden />
          {t("review.historyUnsure")}
        </p>
      )}
      <ul className="grid gap-1 text-sm">
        {history.experiences.map((e, i) => (
          <li key={i} className="break-words">
            {e.title}
            <span className="text-muted-foreground">{t("at")}</span>
            {e.company_name}
          </li>
        ))}
      </ul>
      {history.skills.length > 0 && <p className="text-sm break-words text-muted-foreground">{history.skills.map((k) => k.label).join(", ")}</p>}
    </section>
  );
}
