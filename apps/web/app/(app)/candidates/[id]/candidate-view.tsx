"use client";

import { useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { BriefcaseIcon, LinkIcon, LockIcon, MailIcon, PhoneIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { placeLabel } from "@/components/location-fields";
import { PageHeader } from "@/components/page-header";
import { StageChip } from "@/components/stage-chip";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";

type Candidate = Schemas["CandidateDetail"];

// A candidate's profile (PRD §6.5): who they are, how to reach them (when allowed), their
// jobs and the team's notes. AI summary, skills, files and activity come with later steps.
export function CandidateView({ candidate, canNote, timezone }: { candidate: Candidate; canNote: boolean; timezone: string }) {
  const t = useTranslations("candidates");
  const nav = useTranslations("nav");
  const locale = useLocale();
  const [notes, setNotes] = useState(candidate.notes);
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);
  // An explicit timezone, so the server's HTML and the browser's render agree.
  const when = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: timezone });
  const day = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: timezone });
  const years = candidate.total_experience_months == null ? null : t("years", { count: Math.round(candidate.total_experience_months / 6) / 2 });
  const meta = [[candidate.current_title, candidate.current_company].filter(Boolean).join(t("at")), candidate.location && placeLabel(candidate.location, locale), years].filter(Boolean);

  async function addNote(e: React.FormEvent) {
    e.preventDefault();
    if (!note.trim()) return;
    setPending(true);
    const { data } = await api.POST("/candidates/{candidate_id}/notes", { params: { path: { candidate_id: candidate.id } }, body: { body: note } });
    setPending(false);
    if (!data) return toast.error(t("errors.generic"));
    setNotes((n) => [data, ...n]);
    setNote("");
  }

  return (
    <>
      <PageHeader title={candidate.full_name} parent={{ href: "/candidates", label: nav("candidates") }} />
      <div className="grid gap-4 p-4 md:p-5 xl:p-6">
        <p className="flex flex-wrap gap-x-1.5 text-sm text-muted-foreground">
          {[...meta, t(`origin.${candidate.origin}`)].map((part, i) => (
            <span key={i} className="break-words">
              {i > 0 && <span aria-hidden>· </span>}
              {part}
            </span>
          ))}
        </p>
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <div className="grid min-w-0 gap-4">
            <Card title={t("jobs")}>
              {candidate.entries.length ? (
                <ul className="divide-y">
                  {candidate.entries.map((e) => (
                    <li key={e.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5 first:pt-0 last:pb-0">
                      <span className="flex min-w-0 items-center gap-2">
                        <BriefcaseIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                        <Link href={`/jobs/${e.job_id}?tab=candidates`} className="text-sm font-medium break-words hover:underline">
                          {e.job_title}
                        </Link>
                      </span>
                      <span className="flex items-center gap-2 text-xs text-muted-foreground">
                        <StageChip name={e.stage_name} color={e.stage_color} />
                        {e.status_name}
                        <span aria-hidden>·</span>
                        {t("addedOn", { date: day.format(new Date(e.added_at)) })}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted-foreground">{t("noJobs")}</p>
              )}
            </Card>
            <Card title={t("notes")}>
              {canNote && (
                <form onSubmit={addNote} className="grid gap-2">
                  <Label htmlFor="new-note" className="sr-only">
                    {t("addNote")}
                  </Label>
                  <Textarea id="new-note" rows={3} maxLength={5000} placeholder={t("notePlaceholder")} value={note} onChange={(e) => setNote(e.target.value)} />
                  <Button type="submit" variant="secondary" className="justify-self-end" disabled={pending || !note.trim()}>
                    {t("addNote")}
                  </Button>
                </form>
              )}
              {notes.length ? (
                <ul className="grid gap-3">
                  {notes.map((n) => (
                    <li key={n.id} className="grid gap-1 rounded-md bg-surface-subtle p-3">
                      <p className="text-xs text-muted-foreground">
                        <span className="font-medium text-foreground">{n.author_name}</span> · {when.format(new Date(n.created_at))}
                      </p>
                      <p className="text-sm break-words whitespace-pre-line">{n.body}</p>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted-foreground">{t("noNotes")}</p>
              )}
            </Card>
          </div>
          <div className="grid min-w-0 gap-4">
            <Card title={t("contact")}>
              {candidate.contacts ? (
                candidate.contacts.length ? (
                  <ul className="grid gap-1">
                    {candidate.contacts.map((c) => {
                      const Icon = c.kind === "email" ? MailIcon : PhoneIcon;
                      return (
                        <li key={c.kind + c.value}>
                          <a href={`${c.kind === "email" ? "mailto" : "tel"}:${c.value}`} className="-mx-2 flex min-h-11 items-center gap-2 rounded-md px-2 text-sm break-all hover:bg-surface-subtle md:min-h-9">
                            <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                            {c.value}
                          </a>
                        </li>
                      );
                    })}
                  </ul>
                ) : (
                  <p className="text-sm text-muted-foreground">{t("noContact")}</p>
                )
              ) : (
                <p className="flex items-start gap-2 text-sm text-muted-foreground">
                  <LockIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
                  {candidate.has_contact ? t("contactHidden") : t("noContact")}
                </p>
              )}
            </Card>
            <Card title={t("links")}>
              {candidate.links.length ? (
                <ul className="grid gap-1">
                  {candidate.links.map((l) => (
                    <li key={l.url}>
                      <a href={l.url} target="_blank" rel="noopener noreferrer" className="-mx-2 flex min-h-11 items-center gap-2 rounded-md px-2 text-sm break-all hover:bg-surface-subtle md:min-h-9">
                        <LinkIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                        <span>
                          <span className="sr-only">{t(`linkKind.${l.kind}`)}: </span>
                          {l.url.replace(/^https?:\/\/(www\.)?/, "")}
                        </span>
                      </a>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted-foreground">{t("noLinks")}</p>
              )}
            </Card>
          </div>
        </div>
      </div>
    </>
  );
}

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-3 rounded-lg border bg-surface p-4">
      <h2 className="text-xs font-medium tracking-wide text-subtle-foreground uppercase">{title}</h2>
      {children}
    </section>
  );
}
