"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { BriefcaseIcon, DownloadIcon, FileTextIcon, LinkIcon, LockIcon, MailIcon, PhoneIcon, ShieldCheckIcon, SparklesIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { ClashNote } from "@/components/clash";
import { CandidateEmails } from "./candidate-emails";
import { CandidateInterviews } from "./candidate-interviews";
import { CandidatePortal } from "./candidate-portal";
import { placeLabel } from "@/components/location-fields";
import { FormSheet } from "@/components/form-sheet";
import { CoverageChips, MatchScore } from "@/components/match-score";
import { PageHeader } from "@/components/page-header";
import { RowMenu } from "@/components/row-menu";
import { StageChip } from "@/components/stage-chip";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";

type Candidate = Schemas["CandidateDetail"];

// A candidate's profile (PRD §6.5): who they are, how to reach them (when allowed), their
// work history and resumes, their jobs and the team's notes, where the profile came from, and
// the privacy actions (export, permanent delete). AI summary and activity come later.
export function CandidateView({ candidate, applications, canNote, canPrivacy, timezone }: { candidate: Candidate; applications: Schemas["ApplicationView"][]; canNote: boolean; canPrivacy: boolean; timezone: string }) {
  const t = useTranslations("candidates");
  const p = useTranslations("candidates.privacy");
  const src = useTranslations("sourcing.source");
  const router = useRouter();
  const [deleting, setDeleting] = useState(false);
  const [deletePending, setDeletePending] = useState(false);
  const nav = useTranslations("nav");
  const ap = useTranslations("candidates.applications");
  const m = useTranslations("candidates.match");
  const locale = useLocale();
  const [notes, setNotes] = useState(candidate.notes);
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);
  // An explicit timezone, so the server's HTML and the browser's render agree.
  const when = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: timezone });
  const day = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: timezone });
  const years = candidate.total_experience_months == null ? null : t("years", { count: Math.round(candidate.total_experience_months / 6) / 2 });
  const meta = [[candidate.current_title, candidate.current_company].filter(Boolean).join(t("at")), candidate.location && placeLabel(candidate.location, locale), years].filter(Boolean);

  // Date-only values: format in UTC so "2021-01-01" never shows as December 2020.
  const month = new Intl.DateTimeFormat(locale, { month: "short", year: "numeric", timeZone: "UTC" });
  const span = (a: string | null, b: string | null, current: boolean) =>
    [a && month.format(new Date(a)), current ? t("present") : b && month.format(new Date(b))].filter(Boolean).join(" – ");
  const h = candidate.history;
  // Experience is stored in months; show years like the header does.
  const changeValue = (ch: Candidate["changes"][number], v: string | null) =>
    v == null || v === "" ? t("changes.empty") : ch.field === "experience" ? t("years", { count: Math.round(Number(v) / 6) / 2 }) : v;

  async function download(fileId: string) {
    const { data } = await api.GET("/candidates/{candidate_id}/resumes/{file_id}", { params: { path: { candidate_id: candidate.id, file_id: fileId } } });
    if (!data) return toast.error(t("errors.generic"));
    window.location.assign(data.url);
  }

  // A subject access request: everything held on them, as a JSON file.
  async function exportData() {
    const { data } = await api.GET("/candidates/{candidate_id}/export", { params: { path: { candidate_id: candidate.id } } });
    if (!data) return toast.error(t("errors.generic"));
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: `candidate-${candidate.id}.json` });
    a.click();
    URL.revokeObjectURL(url);
    toast.success(p("exported"));
  }

  async function remove(e: React.FormEvent) {
    e.preventDefault();
    setDeletePending(true);
    const { response } = await api.DELETE("/candidates/{candidate_id}", { params: { path: { candidate_id: candidate.id } } });
    setDeletePending(false);
    if (!response.ok) return toast.error(response.status === 403 ? p("forbidden") : t("errors.generic"));
    toast.success(p("deleted", { name: candidate.full_name }));
    router.push("/candidates");
  }

  // Legal basis follows how they reached the workspace (PRD §9.5).
  const basis = ["sourcing", "bank"].includes(candidate.origin) ? "public" : ["careers", "job_board"].includes(candidate.origin) ? "applied" : "team";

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
      <PageHeader
        title={candidate.full_name}
        parent={{ href: "/candidates", label: nav("candidates") }}
        action={
          canPrivacy && (
            <RowMenu
              name={candidate.full_name}
              items={[
                { label: p("export"), onSelect: () => void exportData() },
                { label: p("delete"), onSelect: () => setDeleting(true), destructive: true },
              ]}
            />
          )
        }
      />
      <FormSheet open={deleting} onOpenChange={setDeleting} title={p("deleteTitle", { name: candidate.full_name })} description={p("deleteBody")} submitLabel={p("deleteConfirm")} pending={deletePending} destructive onSubmit={remove}>
        <ul className="grid list-disc gap-1 ps-5 text-sm">
          <li>{p("deleteWhat")}</li>
          <li>{p("deleteBlock")}</li>
          <li>{p("deleteExport")}</li>
        </ul>
      </FormSheet>
      <div className="grid gap-4 p-4 md:p-5 xl:p-6">
        <p className="flex flex-wrap gap-x-1.5 text-sm text-muted-foreground">
          {[...meta, t(`origin.${candidate.origin}`)].map((part, i) => (
            <span key={i} className="break-words">
              {i > 0 && <span aria-hidden>· </span>}
              {part}
            </span>
          ))}
        </p>
        <ClashNote clashes={candidate.clashes} />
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
                      {e.match && (
                        // Match insight (PRD §6.5): the fit for this job and the must-haves found.
                        <div className="grid w-full gap-1.5">
                          <p className="flex flex-wrap items-baseline gap-2 text-sm">
                            <span className="text-muted-foreground">{m("label")}</span>
                            <MatchScore match={e.match} />
                            <span className="text-xs text-muted-foreground">{e.match.ai ? m("fromAi") : e.match.from_sourcing ? m("fromSourcing") : m("fromRules")}</span>
                          </p>
                          <CoverageChips coverage={e.match.coverage} label={m("coverage", { job: e.job_title })} />
                          {(e.match.reasons.length > 0 || e.match.concerns.length > 0) && (
                            <div className="grid gap-2 rounded-md bg-ai-soft p-3 text-sm sm:grid-cols-2">
                              {e.match.reasons.length > 0 && (
                                <div className="grid gap-1">
                                  <p className="flex items-center gap-1 text-xs font-medium text-ai">
                                    <SparklesIcon className="size-3.5" aria-hidden />
                                    {m("reasons")}
                                  </p>
                                  <ul className="grid list-disc gap-0.5 ps-4">
                                    {e.match.reasons.map((r) => (
                                      <li key={r}>{r}</li>
                                    ))}
                                  </ul>
                                </div>
                              )}
                              {e.match.concerns.length > 0 && (
                                <div className="grid gap-1">
                                  <p className="text-xs font-medium text-muted-foreground">{m("concerns")}</p>
                                  <ul className="grid list-disc gap-0.5 ps-4">
                                    {e.match.concerns.map((r) => (
                                      <li key={r}>{r}</li>
                                    ))}
                                  </ul>
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted-foreground">{t("noJobs")}</p>
              )}
            </Card>
            <Card title={t("emails")}>
              <CandidateEmails candidateId={candidate.id} name={candidate.full_name} entries={candidate.entries} timezone={timezone} />
            </Card>
            <Card title={t("interviews")}>
              <CandidateInterviews candidateId={candidate.id} name={candidate.full_name} entries={candidate.entries} timezone={timezone} />
            </Card>
            <Card title={t("portal")}>
              <CandidatePortal candidateId={candidate.id} name={candidate.full_name} entries={candidate.entries} timezone={timezone} />
            </Card>
            {applications.length > 0 && (
              // How they applied (PRD §6.7): which page or whose referral, and their answers.
              <Card title={ap("title")}>
                <ul className="divide-y">
                  {applications.map((a) => (
                    <li key={a.id} className="grid gap-2 py-2.5 first:pt-0 last:pb-0">
                      <p className="text-sm">
                        <span className="font-medium break-words">{a.job_title}</span>
                        <span className="text-muted-foreground">
                          {" · "}
                          {a.referrer_name ? ap("referredBy", { name: a.referrer_name }) : ap(`source.${a.source}`)}
                          {" · "}
                          {day.format(new Date(a.created_at))}
                        </span>
                      </p>
                      {a.answers.length > 0 && (
                        <dl className="grid gap-1.5 text-sm">
                          {a.answers.map((x) => (
                            <div key={x.question} className="grid gap-0.5">
                              <dt className="text-xs text-muted-foreground">{x.question}</dt>
                              <dd className="break-words whitespace-pre-line">{x.answer || t("changes.empty")}</dd>
                            </div>
                          ))}
                        </dl>
                      )}
                    </li>
                  ))}
                </ul>
              </Card>
            )}
            {h.experiences.length > 0 && (
              <Card title={t("experience")}>
                <ol className="grid gap-3">
                  {h.experiences.map((e, i) => (
                    <li key={i} className="grid gap-0.5">
                      <p className="text-sm font-medium break-words">{e.title}</p>
                      <p className="text-sm break-words text-muted-foreground">{e.company_name}</p>
                      {(e.start_date || e.end_date || e.is_current) && <p className="text-xs text-subtle-foreground tabular-nums">{span(e.start_date, e.end_date, e.is_current)}</p>}
                    </li>
                  ))}
                </ol>
              </Card>
            )}
            {(h.skills.length > 0 || h.educations.length > 0) && (
              <Card title={t("skillsEducation")}>
                {h.skills.length > 0 && (
                  <ul className="flex flex-wrap gap-1.5" aria-label={t("skills")}>
                    {h.skills.map((k) => (
                      <li key={k.skill_id} className="rounded-md bg-surface-subtle px-2 py-1 text-xs">
                        {k.label}
                      </li>
                    ))}
                  </ul>
                )}
                {h.educations.length > 0 && (
                  <ul className="grid gap-2" aria-label={t("education")}>
                    {h.educations.map((e, i) => (
                      <li key={i} className="text-sm break-words">
                        <span className="font-medium">{[e.degree, e.field].filter(Boolean).join(", ") || e.institution}</span>
                        {(e.degree || e.field) && <span className="text-muted-foreground"> · {e.institution}</span>}
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            )}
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
            {candidate.changes.length > 0 && (
              <Card title={t("changes.title")}>
                <ul className="grid gap-2">
                  {candidate.changes.map((ch, i) => (
                    <li key={i} className="grid gap-1 rounded-md bg-surface-subtle p-3 text-sm">
                      <p className="text-xs text-muted-foreground">
                        <span className="font-medium text-foreground">{t(`changes.field.${ch.field}`)}</span> · {ch.changed_by_name} · {when.format(new Date(ch.changed_at))} · {t(`changes.source.${ch.source}`)}
                        {ch.reverted && <> · {t("changes.reverted")}</>}
                      </p>
                      {ch.hidden ? (
                        <p className="text-muted-foreground">{t("changes.hidden")}</p>
                      ) : (
                        <p className={ch.reverted ? "text-muted-foreground line-through" : undefined}>
                          <span className="sr-only">{t("changes.from")} </span>
                          <span className="break-words">{changeValue(ch, ch.old_value)}</span>
                          <span aria-hidden> → </span>
                          <span className="sr-only"> {t("changes.to")} </span>
                          <span className="font-medium break-words">{changeValue(ch, ch.new_value)}</span>
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              </Card>
            )}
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
            {candidate.resumes.length > 0 && (
              <Card title={t("resumes")}>
                <ul className="grid gap-1">
                  {candidate.resumes.map((r) => (
                    <li key={r.file_id}>
                      <button type="button" onClick={() => void download(r.file_id)} className="-mx-2 flex min-h-11 w-[calc(100%+1rem)] items-center gap-2 rounded-md px-2 text-left text-sm hover:bg-surface-subtle md:min-h-9">
                        <FileTextIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                        <span className="min-w-0 flex-1 break-all">{r.filename}</span>
                        <span className="shrink-0 text-xs text-muted-foreground">{t("version", { n: r.version })}</span>
                        <DownloadIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                        <span className="sr-only">{t("download")}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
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
            <Card title={p("sourceTitle")}>
              <p className="flex items-start gap-2 text-sm">
                <ShieldCheckIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                <span>
                  <span className="font-medium">{t(`origin.${candidate.origin}`)}</span> · {p(`basis.${basis}`)}
                </span>
              </p>
              {candidate.sources.length > 0 && (
                <ul className="grid gap-1">
                  {candidate.sources.map((s, i) => (
                    <li key={i} className="text-sm text-muted-foreground">
                      {s.url ? (
                        <a href={s.url} target="_blank" rel="noopener noreferrer" className="font-medium text-foreground hover:underline">
                          {src.has(s.connector_key) ? src(s.connector_key as "github") : s.connector_key}
                        </a>
                      ) : (
                        <span className="font-medium text-foreground">{src.has(s.connector_key) ? src(s.connector_key as "github") : s.connector_key}</span>
                      )}{" "}
                      · {p("foundOn", { date: day.format(new Date(s.fetched_at)) })}
                    </li>
                  ))}
                </ul>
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
