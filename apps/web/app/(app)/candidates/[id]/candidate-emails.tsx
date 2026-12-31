"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { CircleAlertIcon, InboxIcon, ListOrderedIcon, Loader2Icon, MailIcon, SendIcon, UsersIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { FormSheet } from "@/components/form-sheet";
import { MergeFields } from "@/components/merge-fields";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";

type Context = Schemas["EmailContext"];
type Entry = { job_id: string; job_title: string };

function useErrorText() {
  const t = useTranslations("email.errors");
  return (error: unknown) => {
    const key = (error as { detail?: unknown } | undefined)?.detail;
    return typeof key === "string" && t.has(key as "generic") ? t(key as "generic") : t("generic");
  };
}

// The candidate's emails (PRD §15): what was sent and what they replied, their sequence, and
// the way to write to them from the member's own mailbox. The contact rule (PRD §6.8) shows
// as a warning, or blocks sending.
export function CandidateEmails({ candidateId, name, entries, timezone }: { candidateId: string; name: string; entries: Entry[]; timezone: string }) {
  const t = useTranslations("email.candidate");
  const locale = useLocale();
  const errorText = useErrorText();
  const [ctx, setCtx] = useState<Context | null>(null);
  const [failed, setFailed] = useState(false);
  const [composing, setComposing] = useState(false);
  const [enrolling, setEnrolling] = useState(false);
  const [stopping, setStopping] = useState<string | null>(null);
  const when = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: timezone });
  const day = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: timezone });

  const [version, setVersion] = useState(0);
  const load = () => setVersion((v) => v + 1);
  useEffect(() => {
    let live = true;
    void api.GET("/candidates/{candidate_id}/emails", { params: { path: { candidate_id: candidateId } } }).then(({ data }) => {
      if (!live) return;
      if (data) setCtx(data);
      else setFailed(true);
    });
    return () => {
      live = false;
    };
  }, [candidateId, version]);

  async function stop(id: string) {
    setStopping(id);
    const { data, error } = await api.POST("/sequence-enrollments/{enrollment_id}/stop", { params: { path: { enrollment_id: id } } });
    setStopping(null);
    if (!data) return toast.error(errorText(error));
    toast.success(t("stopped"));
    load();
  }

  if (failed) return null; // no access to their emails: the card stays out of the way
  if (!ctx)
    return (
      <div className="grid gap-3" aria-busy="true">
        <div className="skeleton h-4 w-24 rounded-sm" />
        <div className="skeleton h-14 rounded-md" />
        <div className="skeleton h-14 rounded-md" />
      </div>
    );

  const active = ctx.enrollments.find((e) => e.status === "active");
  const warn = ctx.recent && !ctx.recent.mine && ctx.can_send ? t("recent", { name: ctx.recent.by_name, date: day.format(new Date(ctx.recent.at)) }) : null;

  return (
    <div className="grid gap-3">
      {ctx.can_send ? (
        <div className="flex flex-wrap gap-2">
          <Button type="button" onClick={() => setComposing(true)}>
            <SendIcon aria-hidden />
            {t("write")}
          </Button>
          {!active && (
            <Button type="button" variant="secondary" onClick={() => setEnrolling(true)}>
              <ListOrderedIcon aria-hidden />
              {t("addToSequence")}
            </Button>
          )}
        </div>
      ) : (
        ctx.reason !== "no_permission" && (
          <p className="flex items-start gap-2 text-sm text-muted-foreground">
            <CircleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span>
              {t(`reason.${ctx.reason ?? "generic"}`, { days: ctx.block_days })}
              {(ctx.reason === "no_mailbox" || ctx.reason === "mailbox_expired") && (
                <>
                  {" "}
                  <Link href="/settings/profile" className="font-medium text-primary-text underline-offset-2 hover:underline">
                    {t("connect")}
                  </Link>
                </>
              )}
            </span>
          </p>
        )
      )}
      <Warn text={warn} />
      {ctx.enrollments.length > 0 && (
        <ul className="grid gap-2">
          {ctx.enrollments.slice(0, 3).map((e) => (
            <li key={e.id} className="flex flex-wrap items-center gap-2 rounded-md bg-surface-subtle p-3 text-sm">
              <ListOrderedIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="min-w-0 flex-1 break-words">
                <span className="font-medium">{e.sequence_name}</span>
                <span className="text-muted-foreground">
                  {" · "}
                  {e.status === "active" && e.next_step_position
                    ? t("nextStep", { n: e.next_step_position, of: e.steps, date: e.next_send_at ? day.format(new Date(e.next_send_at)) : "" })
                    : t(`status.${e.status}`)}
                </span>
              </span>
              {e.status === "active" && (
                <Button type="button" variant="ghost" size="sm" disabled={stopping === e.id} onClick={() => void stop(e.id)}>
                  {stopping === e.id && <Loader2Icon className="animate-spin" aria-hidden />}
                  {t("stop")}
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {ctx.messages.length ? (
        <ul className="grid gap-2">
          {ctx.messages.map((m) => {
            const reply = m.direction === "inbound";
            const Icon = reply ? InboxIcon : MailIcon;
            return (
              <li key={m.id} className="grid gap-1 rounded-md border p-3">
                <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-muted-foreground">
                  <Icon className="size-3.5 shrink-0" aria-hidden />
                  <span className="font-medium text-foreground">{reply ? t("reply", { name }) : t("sent", { name: m.sender_name ?? "" })}</span>
                  <span aria-hidden>·</span>
                  {when.format(new Date(m.at))}
                  {m.sequence_name && (
                    <>
                      <span aria-hidden>·</span>
                      {m.sequence_name}
                    </>
                  )}
                </p>
                {m.subject && <p className="text-sm font-medium break-words">{m.subject}</p>}
                {m.body_preview && <p className="line-clamp-3 text-sm break-words whitespace-pre-line text-muted-foreground">{m.body_preview}</p>}
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">{t("none")}</p>
      )}
      {composing && <ComposeSheet candidateId={candidateId} entries={entries} warn={warn} onClose={() => setComposing(false)} onSent={load} />}
      {enrolling && <EnrollSheet candidateId={candidateId} entries={entries} warn={warn} onClose={() => setEnrolling(false)} onDone={load} />}
    </div>
  );
}

function JobSelect({ id, entries, value, onChange }: { id: string; entries: Entry[]; value: string; onChange: (v: string) => void }) {
  const t = useTranslations("email.candidate");
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{t("job")}</Label>
      <Select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{t("noJob")}</option>
        {entries.map((e) => (
          <option key={e.job_id} value={e.job_id}>
            {e.job_title}
          </option>
        ))}
      </Select>
    </div>
  );
}

function Warn({ text }: { text: string | null }) {
  if (!text) return null;
  return (
    <p role="note" className="flex items-start gap-2 rounded-md border border-warning/30 bg-warning-soft px-3 py-2 text-sm">
      <UsersIcon className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
      <span className="break-words">{text}</span>
    </p>
  );
}

function ComposeSheet({ candidateId, entries, warn, onClose, onSent }: { candidateId: string; entries: Entry[]; warn: string | null; onClose: () => void; onSent: () => void }) {
  const t = useTranslations("email.candidate");
  const e = useTranslations("email");
  const errorText = useErrorText();
  const [templates, setTemplates] = useState<Schemas["EmailTemplate"][]>([]);
  const [templateId, setTemplateId] = useState("");
  const [jobId, setJobId] = useState(entries.length === 1 ? entries[0].job_id : "");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [errors, setErrors] = useState<{ subject?: string; body?: string; form?: string }>({});
  const [pending, setPending] = useState(false);
  const [filling, setFilling] = useState(false);
  const bodyRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    void api.GET("/email-templates").then(({ data }) => setTemplates(data ?? []));
  }, []);

  // Picking a template fills subject and body for this candidate; both stay editable.
  async function fill(tid: string, job: string) {
    if (!tid) return;
    setFilling(true);
    const { data, error } = await api.POST("/candidates/{candidate_id}/emails/draft", { params: { path: { candidate_id: candidateId } }, body: { template_id: tid, job_id: job || null } });
    setFilling(false);
    if (!data) return setErrors({ form: errorText(error) });
    setSubject(data.subject);
    setBody(data.body);
  }

  async function submit(ev: React.FormEvent) {
    ev.preventDefault();
    const next = { subject: subject.trim() ? undefined : e("required"), body: body.trim() ? undefined : e("required") };
    setErrors(next);
    if (next.subject || next.body) return;
    setPending(true);
    const { data, error } = await api.POST("/candidates/{candidate_id}/emails", { params: { path: { candidate_id: candidateId } }, body: { subject: subject.trim(), body, job_id: jobId || null } });
    setPending(false);
    if (!data) return setErrors({ form: errorText(error) });
    toast.success(t("sentToast"));
    onSent();
    onClose();
  }

  return (
    <FormSheet open onOpenChange={(o) => !o && onClose()} title={t("write")} description={t("writeBody")} submitLabel={t("send")} pending={pending} disabled={filling} onSubmit={submit}>
      <Warn text={warn} />
      <div className="grid gap-1.5">
        <Label htmlFor="mail-template">{t("template")}</Label>
        <Select
          id="mail-template"
          value={templateId}
          onChange={(ev) => {
            setTemplateId(ev.target.value);
            void fill(ev.target.value, jobId);
          }}
        >
          <option value="">{t("noTemplate")}</option>
          {templates.map((x) => (
            <option key={x.id} value={x.id}>
              {x.name}
            </option>
          ))}
        </Select>
      </div>
      <JobSelect
        id="mail-job"
        entries={entries}
        value={jobId}
        onChange={(v) => {
          setJobId(v);
          void fill(templateId, v);
        }}
      />
      <div className="grid gap-1.5">
        <Label htmlFor="mail-subject">{e("subject")}</Label>
        <Input id="mail-subject" maxLength={200} value={subject} onChange={(ev) => setSubject(ev.target.value)} aria-invalid={!!errors.subject} aria-describedby={errors.subject ? "mail-subject-error" : undefined} />
        {errors.subject && (
          <p id="mail-subject-error" className="text-sm text-danger">
            {errors.subject}
          </p>
        )}
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="mail-body">{e("message")}</Label>
        <Textarea id="mail-body" ref={bodyRef} rows={10} maxLength={20000} value={body} onChange={(ev) => setBody(ev.target.value)} aria-invalid={!!errors.body} aria-describedby={errors.body ? "mail-body-error" : undefined} />
        {errors.body && (
          <p id="mail-body-error" className="text-sm text-danger">
            {errors.body}
          </p>
        )}
      </div>
      <MergeFields target={bodyRef} onInsert={setBody} />
      {errors.form && (
        <p role="alert" className="text-sm text-danger">
          {errors.form}
        </p>
      )}
    </FormSheet>
  );
}

function EnrollSheet({ candidateId, entries, warn, onClose, onDone }: { candidateId: string; entries: Entry[]; warn: string | null; onClose: () => void; onDone: () => void }) {
  const t = useTranslations("email.candidate");
  const errorText = useErrorText();
  const [sequences, setSequences] = useState<Schemas["Sequence"][] | null>(null);
  const [sequenceId, setSequenceId] = useState("");
  const [jobId, setJobId] = useState(entries.length === 1 ? entries[0].job_id : "");
  const [error, setError] = useState<string>();
  const [pending, setPending] = useState(false);

  useEffect(() => {
    void api.GET("/sequences").then(({ data }) => {
      const usable = (data ?? []).filter((q) => q.active && q.steps.length);
      setSequences(usable);
      setSequenceId(usable[0]?.id ?? "");
    });
  }, []);
  const chosen = sequences?.find((q) => q.id === sequenceId);

  async function submit(ev: React.FormEvent) {
    ev.preventDefault();
    if (!sequenceId) return;
    setPending(true);
    const { data, error: err } = await api.POST("/candidates/{candidate_id}/sequences", { params: { path: { candidate_id: candidateId } }, body: { sequence_id: sequenceId, job_id: jobId || null } });
    setPending(false);
    if (!data) return setError(errorText(err));
    toast.success(t("enrolled", { name: data.sequence_name }));
    onDone();
    onClose();
  }

  return (
    <FormSheet open onOpenChange={(o) => !o && onClose()} title={t("addToSequence")} description={t("sequenceBody")} submitLabel={t("start")} pending={pending} disabled={!sequenceId} onSubmit={submit}>
      <Warn text={warn} />
      {sequences === null ? (
        <div className="skeleton h-11 rounded-md" aria-busy="true" />
      ) : sequences.length ? (
        <div className="grid gap-1.5">
          <Label htmlFor="seq-pick">{t("sequence")}</Label>
          <Select id="seq-pick" value={sequenceId} onChange={(ev) => setSequenceId(ev.target.value)}>
            {sequences.map((q) => (
              <option key={q.id} value={q.id}>
                {q.name}
              </option>
            ))}
          </Select>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">
          {t("noSequences")}{" "}
          <Link href="/settings/email" className="font-medium text-primary-text underline-offset-2 hover:underline">
            {t("makeOne")}
          </Link>
        </p>
      )}
      {chosen && (
        <ol className="grid gap-1 text-sm">
          {chosen.steps.map((s) => (
            <li key={s.position} className="flex gap-2">
              <span className="text-muted-foreground tabular-nums">{s.position}.</span>
              <span className="break-words">
                {s.template_name}
                <span className="text-muted-foreground"> · {s.position === 1 ? t("afterStart", { count: s.delay_days }) : t("afterPrevious", { count: s.delay_days })}</span>
              </span>
            </li>
          ))}
        </ol>
      )}
      <JobSelect id="seq-job" entries={entries} value={jobId} onChange={setJobId} />
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
    </FormSheet>
  );
}
