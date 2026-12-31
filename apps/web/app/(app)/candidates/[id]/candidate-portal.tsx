"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { CircleAlertIcon, CircleCheckIcon, CircleDashedIcon, CircleIcon, ClockIcon, LinkIcon, PlusIcon, XIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { FormSheet } from "@/components/form-sheet";
import { RowMenu } from "@/components/row-menu";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { withUndo } from "@/lib/undo";
import { FieldError, MeetingFields, type Meeting, PeoplePicker, toInstant, toWall, useMembers } from "./candidate-interviews";

type Context = Schemas["PortalContext"];
type Invite = Schemas["PortalInvite"];
type Entry = { job_id: string; job_title: string };
const STATE_ICON = { open: CircleDashedIcon, completed: CircleCheckIcon, expired: ClockIcon, revoked: XIcon } as const;

function useErrorText() {
  const t = useTranslations("portal.errors");
  return (error: unknown) => {
    const key = (error as { detail?: unknown } | undefined)?.detail;
    return typeof key === "string" && t.has(key as "generic") ? t(key as "generic") : t("generic");
  };
}

// The candidate portal (PRD §15): a private link, emailed from the member's mailbox, where the
// candidate confirms their details, finishes an assessment and picks an interview time.
export function CandidatePortal({ candidateId, name, entries, timezone }: { candidateId: string; name: string; entries: Entry[]; timezone: string }) {
  const t = useTranslations("portal");
  const e = useTranslations("email.candidate");
  const c = useTranslations("common");
  const locale = useLocale();
  const errorText = useErrorText();
  const [ctx, setCtx] = useState<Context | null>(null);
  const [failed, setFailed] = useState(false);
  const [sending, setSending] = useState(false);
  const [hidden, setHidden] = useState<string | null>(null);
  const day = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: timezone });
  const when = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: timezone });

  const [version, setVersion] = useState(0);
  const load = () => setVersion((v) => v + 1);
  useEffect(() => {
    let live = true;
    void api.GET("/candidates/{candidate_id}/portal", { params: { path: { candidate_id: candidateId } } }).then(({ data }) => {
      if (!live) return;
      if (data) setCtx(data);
      else setFailed(true);
    });
    return () => {
      live = false;
    };
  }, [candidateId, version]);

  function revoke(inv: Invite) {
    setHidden(inv.id);
    withUndo({
      message: t("revoked"),
      undoLabel: c("undo"),
      undo: () => setHidden(null),
      commit: async () => {
        const { data, error } = await api.POST("/portal-invites/{invite_id}/revoke", { params: { path: { invite_id: inv.id } } });
        setHidden(null);
        if (!data) toast.error(errorText(error));
        load();
      },
    });
  }

  if (failed) return null;
  if (!ctx)
    return (
      <div className="grid gap-3" aria-busy="true">
        <div className="skeleton h-4 w-40 rounded-sm" />
        <div className="skeleton h-20 rounded-md" />
      </div>
    );

  return (
    <div className="grid gap-3">
      {ctx.can_invite ? (
        <div>
          <Button type="button" onClick={() => setSending(true)}>
            <LinkIcon aria-hidden />
            {t("send")}
          </Button>
        </div>
      ) : (
        ctx.reason !== "no_permission" && (
          <p className="flex items-start gap-2 text-sm text-muted-foreground">
            <CircleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span>
              {e(`reason.${ctx.reason ?? "generic"}`, { days: 0 })}
              {(ctx.reason === "no_mailbox" || ctx.reason === "mailbox_expired") && (
                <>
                  {" "}
                  <Link href="/settings/profile" className="font-medium text-primary-text underline-offset-2 hover:underline">
                    {e("connect")}
                  </Link>
                </>
              )}
            </span>
          </p>
        )
      )}
      {ctx.invites.length ? (
        <ul className="grid gap-2">
          {ctx.invites
            .filter((inv) => inv.id !== hidden)
            .slice(0, 3)
            .map((inv) => {
              const open = inv.state === "open";
              const steps: { done: boolean; label: string }[] = [
                ...(inv.ask_details ? [{ done: !!inv.details_at, label: inv.details_at ? t("step.detailsDone", { date: day.format(new Date(inv.details_at)) }) : t("step.details") }] : []),
                ...(inv.assessment_url ? [{ done: !!inv.assessment_at, label: inv.assessment_at ? t("step.assessmentDone", { name: inv.assessment_name || t("assessment") }) : t("step.assessment", { name: inv.assessment_name || t("assessment") }) }] : []),
                ...(inv.slot_minutes ? [{ done: !!inv.interview_id, label: inv.picked_at ? t("step.picked", { when: when.format(new Date(inv.picked_at)) }) : t("step.pick", { count: inv.slot_times.length }) }] : []),
              ];
              return (
                <li key={inv.id} className={`grid gap-2 rounded-md border p-3 ${open ? "" : "bg-surface-subtle"}`}>
                  <div className="flex items-start gap-2">
                    <div className="grid min-w-0 flex-1 gap-0.5">
                      <p className="text-sm font-medium break-words">{inv.job_title}</p>
                      <p className="text-xs text-muted-foreground">
                        {t("sentBy", { name: inv.sent_by_name, date: day.format(new Date(inv.created_at)) })}
                        {" · "}
                        {open ? t("until", { date: day.format(new Date(inv.expires_at)) }) : null}
                        {open && " · "}
                        {inv.opened_at ? t("opened") : t("notOpened")}
                      </p>
                    </div>
                    <StatusBadge icon={STATE_ICON[inv.state]} label={t(`state.${inv.state}`)} tone={open ? "info" : "muted"} />
                    {inv.can_revoke && <RowMenu name={inv.job_title} items={[{ label: t("revoke"), onSelect: () => revoke(inv), destructive: true }]} />}
                  </div>
                  <ul className="grid gap-1">
                    {steps.map((s) => (
                      <li key={s.label} className="flex items-start gap-2 text-sm">
                        {s.done ? <CircleCheckIcon className="mt-0.5 size-4 shrink-0 text-success" aria-hidden /> : <CircleIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />}
                        <span className="break-words">
                          <span className="sr-only">{s.done ? t("doneSr") : t("waitingSr")}</span>
                          {s.label}
                        </span>
                      </li>
                    ))}
                  </ul>
                </li>
              );
            })}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">{t("none")}</p>
      )}
      {sending && <InviteSheet candidateId={candidateId} name={name} entries={entries} timezone={timezone} meetings={ctx.meetings} onClose={() => setSending(false)} onDone={load} />}
    </div>
  );
}

type Time = { key: number; date: string; time: string };

function InviteSheet({ candidateId, name, entries, timezone, meetings, onClose, onDone }: { candidateId: string; name: string; entries: Entry[]; timezone: string; meetings: Meeting[]; onClose: () => void; onDone: () => void }) {
  const t = useTranslations("portal");
  const iv = useTranslations("interview");
  const errorText = useErrorText();
  const members = useMembers();
  const [jobId, setJobId] = useState(entries.length === 1 ? entries[0].job_id : "");
  const [askDetails, setAskDetails] = useState(true);
  const [askTest, setAskTest] = useState(false);
  const [testName, setTestName] = useState("");
  const [testUrl, setTestUrl] = useState("");
  const [askTimes, setAskTimes] = useState(false);
  // Defaults: tomorrow and the day after, 10:00, in the member's timezone.
  const [times, setTimes] = useState<Time[]>(() => {
    const base = Date.now();
    return [1, 2].map((d) => ({ key: d, date: toWall(new Date(base + d * 86_400_000).toISOString(), timezone).date, time: "10:00" }));
  });
  const [duration, setDuration] = useState(45);
  const [people, setPeople] = useState<string[]>([]);
  const [meeting, setMeeting] = useState<Meeting>(meetings[0] ?? "phone");
  const [location, setLocation] = useState("");
  const [notes, setNotes] = useState("");
  const [message, setMessage] = useState("");
  const [errors, setErrors] = useState<{ job?: string; steps?: string; testUrl?: string; times?: string; location?: string; form?: string }>({});
  const [pending, setPending] = useState(false);
  const video = meeting === "google_meet" || meeting === "teams";

  async function submit(ev: React.FormEvent) {
    ev.preventDefault();
    const filled = times.filter((x) => x.date && x.time);
    const next = {
      job: jobId ? undefined : t("required"),
      steps: askDetails || askTest || askTimes ? undefined : t("pickStep"),
      testUrl: askTest && !testUrl.trim().startsWith("https://") ? iv("httpsOnly") : undefined,
      times: askTimes && !filled.length ? t("required") : undefined,
      location: askTimes && (meeting === "link" || meeting === "in_person") && !location.trim() ? t("required") : askTimes && meeting === "link" && !location.trim().startsWith("https://") ? iv("httpsOnly") : undefined,
    };
    setErrors(next);
    if (Object.values(next).some(Boolean)) return;
    setPending(true);
    const { data, error } = await api.POST("/candidates/{candidate_id}/portal", {
      params: { path: { candidate_id: candidateId } },
      body: {
        job_id: jobId,
        ask_details: askDetails,
        assessment_name: askTest ? testName.trim() || null : null,
        assessment_url: askTest ? testUrl.trim() : null,
        slots: askTimes ? { times: filled.map((x) => toInstant(x.date, x.time, timezone)), duration_minutes: duration, interviewer_ids: people, meeting, location: video ? null : location.trim() || null, notes } : null,
        message,
      },
    });
    setPending(false);
    if (!data) return setErrors({ form: errorText(error) });
    toast.success(t("sent", { name }));
    onDone();
    onClose();
  }

  const step = "flex min-h-11 items-start gap-3 text-sm";
  return (
    <FormSheet open onOpenChange={(o) => !o && onClose()} title={t("send")} description={t("sheetBody", { name })} submitLabel={t("sendButton")} pending={pending} onSubmit={submit}>
      <div className="grid gap-1.5">
        <Label htmlFor="pt-job">{iv("job")}</Label>
        <Select id="pt-job" value={jobId} onChange={(e) => setJobId(e.target.value)} aria-invalid={!!errors.job} aria-describedby={errors.job ? "pt-job-error" : undefined}>
          <option value="">{iv("pickJob")}</option>
          {entries.map((e) => (
            <option key={e.job_id} value={e.job_id}>
              {e.job_title}
            </option>
          ))}
        </Select>
        <FieldError id="pt-job-error" text={errors.job} />
      </div>
      <fieldset className="grid gap-2" aria-describedby={errors.steps ? "pt-steps-error" : undefined}>
        <legend className="mb-1 text-sm font-medium">{t("steps")}</legend>
        <label className={step}>
          <input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={askDetails} onChange={(e) => setAskDetails(e.target.checked)} />
          <span className="grid gap-0.5">
            <span>{t("askDetails")}</span>
            <span className="text-xs text-muted-foreground">{t("askDetailsHint")}</span>
          </span>
        </label>
        <label className={step}>
          <input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={askTest} onChange={(e) => setAskTest(e.target.checked)} />
          <span className="grid gap-0.5">
            <span>{t("askTest")}</span>
            <span className="text-xs text-muted-foreground">{t("askTestHint")}</span>
          </span>
        </label>
        {askTest && (
          <div className="ms-7 grid gap-3">
            <div className="grid gap-1.5">
              <Label htmlFor="pt-test-name">{t("testName")}</Label>
              <Input id="pt-test-name" maxLength={200} value={testName} onChange={(e) => setTestName(e.target.value)} placeholder={t("testNamePlaceholder")} />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="pt-test-url">{t("testUrl")}</Label>
              <Input id="pt-test-url" type="url" maxLength={1000} value={testUrl} onChange={(e) => setTestUrl(e.target.value)} placeholder="https://" aria-invalid={!!errors.testUrl} aria-describedby={errors.testUrl ? "pt-test-url-error" : undefined} />
              <FieldError id="pt-test-url-error" text={errors.testUrl} />
            </div>
          </div>
        )}
        <label className={step}>
          <input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={askTimes} disabled={!meetings.length} onChange={(e) => setAskTimes(e.target.checked)} />
          <span className="grid gap-0.5">
            <span>{t("askTimes")}</span>
            <span className="text-xs text-muted-foreground">{meetings.length ? t("askTimesHint") : t("needsCalendar")}</span>
          </span>
        </label>
        <FieldError id="pt-steps-error" text={errors.steps} />
      </fieldset>
      {askTimes && (
        <>
          <fieldset className="grid gap-2">
            <legend className="mb-1 text-sm font-medium">{t("times")}</legend>
            <ul className="grid gap-2">
              {times.map((x, i) => (
                <li key={x.key} className="flex items-end gap-2">
                  <div className="grid min-w-0 flex-1 gap-1">
                    <Label htmlFor={`pt-date-${x.key}`} className="text-xs text-muted-foreground">
                      {t("option", { n: i + 1 })}
                    </Label>
                    <Input id={`pt-date-${x.key}`} type="date" value={x.date} onChange={(e) => setTimes((all) => all.map((y) => (y.key === x.key ? { ...y, date: e.target.value } : y)))} />
                  </div>
                  <div className="grid w-28 gap-1">
                    <Label htmlFor={`pt-time-${x.key}`} className="sr-only">
                      {t("optionTime", { n: i + 1 })}
                    </Label>
                    <Input id={`pt-time-${x.key}`} type="time" step={300} value={x.time} onChange={(e) => setTimes((all) => all.map((y) => (y.key === x.key ? { ...y, time: e.target.value } : y)))} />
                  </div>
                  <Button type="button" variant="ghost" size="icon" aria-label={t("removeOption", { n: i + 1 })} disabled={times.length === 1} onClick={() => setTimes((all) => all.filter((y) => y.key !== x.key))}>
                    <XIcon aria-hidden />
                  </Button>
                </li>
              ))}
            </ul>
            {times.length < 6 && (
              <div>
                <Button type="button" variant="ghost" size="sm" onClick={() => setTimes((all) => [...all, { key: Math.max(...all.map((y) => y.key)) + 1, date: all[all.length - 1].date, time: all[all.length - 1].time }])}>
                  <PlusIcon aria-hidden />
                  {t("addOption")}
                </Button>
              </div>
            )}
            <p className="text-xs text-muted-foreground">{iv("timezone", { tz: timezone })}</p>
            <FieldError id="pt-times-error" text={errors.times} />
          </fieldset>
          <div className="grid gap-1.5">
            <Label htmlFor="pt-duration">{iv("duration")}</Label>
            <Select id="pt-duration" value={duration} onChange={(e) => setDuration(Number(e.target.value))}>
              {[15, 30, 45, 60, 90, 120].map((m) => (
                <option key={m} value={m}>
                  {iv("minutes", { count: m })}
                </option>
              ))}
            </Select>
          </div>
          <PeoplePicker members={members} value={people} onChange={setPeople} />
          <MeetingFields id="pt" meetings={meetings} meeting={meeting} onMeeting={setMeeting} location={location} onLocation={setLocation} error={errors.location} hint={iv("linkMade", { kind: iv(`meeting.${meeting}`) })} />
          <div className="grid gap-1.5">
            <Label htmlFor="pt-notes">{iv("notes")}</Label>
            <Textarea id="pt-notes" rows={3} maxLength={5000} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </div>
        </>
      )}
      <div className="grid gap-1.5">
        <Label htmlFor="pt-message">{t("message")}</Label>
        <Textarea id="pt-message" rows={3} maxLength={2000} value={message} onChange={(e) => setMessage(e.target.value)} aria-describedby="pt-message-hint" />
        <p id="pt-message-hint" className="text-xs text-muted-foreground">
          {t("messageHint")}
        </p>
      </div>
      {errors.form && (
        <p role="alert" className="text-sm text-danger">
          {errors.form}
        </p>
      )}
    </FormSheet>
  );
}
