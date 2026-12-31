"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { CalendarCheckIcon, CalendarPlusIcon, CalendarXIcon, CircleAlertIcon, ExternalLinkIcon, MapPinIcon, PhoneIcon, UserXIcon, VideoIcon } from "lucide-react";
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

type Context = Schemas["InterviewContext"];
type Interview = Schemas["Interview"];
export type Meeting = Schemas["InterviewIn"]["meeting"];
type Entry = { job_id: string; job_title: string };
const DURATIONS = [15, 30, 45, 60, 90, 120];
export const MEETING_ICON = { google_meet: VideoIcon, teams: VideoIcon, link: VideoIcon, in_person: MapPinIcon, phone: PhoneIcon } as const;
const CLOSED_ICON = { completed: CalendarCheckIcon, cancelled: CalendarXIcon, no_show: UserXIcon } as const;

function useErrorText() {
  const t = useTranslations("interview.errors");
  return (error: unknown) => {
    const key = (error as { detail?: unknown } | undefined)?.detail;
    return typeof key === "string" && t.has(key as "generic") ? t(key as "generic") : t("generic");
  };
}

// Wall-clock date and time in the member's timezone ⇄ an exact instant. Two passes settle
// the offset around daylight-saving changes.
function offsetMs(at: number, timeZone: string) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }).formatToParts(at).map((x) => [x.type, x.value]));
  return Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second) - at;
}
export function toInstant(date: string, time: string, timeZone: string) {
  const [y, m, d] = date.split("-").map(Number);
  const [h, mi] = time.split(":").map(Number);
  const wall = Date.UTC(y, m - 1, d, h, mi);
  let at = wall - offsetMs(wall, timeZone);
  at = wall - offsetMs(at, timeZone);
  return new Date(at).toISOString();
}
export function toWall(iso: string, timeZone: string) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
  return { date: `${p.year}-${p.month}-${p.day}`, time: `${p.hour}:${p.minute}` };
}

// A candidate's interviews (PRD §15): booked on the member's own Google or Microsoft calendar,
// which sends the invitations, with a Meet or Teams link, a pasted link, a place or a call.
export function CandidateInterviews({ candidateId, name, entries, timezone }: { candidateId: string; name: string; entries: Entry[]; timezone: string }) {
  const t = useTranslations("interview");
  const c = useTranslations("common");
  const locale = useLocale();
  const errorText = useErrorText();
  const [ctx, setCtx] = useState<Context | null>(null);
  const [now, setNow] = useState(0); // when the list loaded: splits upcoming from past
  const [failed, setFailed] = useState(false);
  const [editing, setEditing] = useState<Interview | "new" | null>(null);
  const [hidden, setHidden] = useState<string | null>(null);
  const day = new Intl.DateTimeFormat(locale, { weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: timezone });
  const time = new Intl.DateTimeFormat(locale, { hour: "numeric", minute: "2-digit", timeZone: timezone });

  const [version, setVersion] = useState(0);
  const load = () => setVersion((v) => v + 1);
  useEffect(() => {
    let live = true;
    void api.GET("/candidates/{candidate_id}/interviews", { params: { path: { candidate_id: candidateId } } }).then(({ data }) => {
      if (!live) return;
      if (data) {
        setCtx(data);
        setNow(Date.now());
      } else setFailed(true);
    });
    return () => {
      live = false;
    };
  }, [candidateId, version]);

  async function close(iv: Interview, status: "completed" | "no_show") {
    const { data, error } = await api.POST("/interviews/{interview_id}/outcome", { params: { path: { interview_id: iv.id } }, body: { status } });
    if (!data) return toast.error(errorText(error));
    toast.success(t(`closed.${status}`));
    load();
  }

  // The calendar tells everyone when the Undo window ends.
  function cancel(iv: Interview) {
    setHidden(iv.id);
    withUndo({
      message: t("cancelled"),
      undoLabel: c("undo"),
      undo: () => setHidden(null),
      commit: async () => {
        const { data, error } = await api.POST("/interviews/{interview_id}/cancel", { params: { path: { interview_id: iv.id } } });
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
        <div className="skeleton h-4 w-32 rounded-sm" />
        <div className="skeleton h-16 rounded-md" />
      </div>
    );

  const shown = ctx.interviews.filter((iv) => iv.id !== hidden);
  const upcoming = shown.filter((iv) => iv.status === "scheduled" && new Date(iv.ends_at).getTime() > now).reverse();
  const past = shown.filter((iv) => !upcoming.includes(iv));

  return (
    <div className="grid gap-3">
      {ctx.can_schedule ? (
        <div>
          <Button type="button" onClick={() => setEditing("new")}>
            <CalendarPlusIcon aria-hidden />
            {t("schedule")}
          </Button>
        </div>
      ) : (
        ctx.reason !== "no_permission" && (
          <p className="flex items-start gap-2 text-sm text-muted-foreground">
            <CircleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span>
              {t(`reason.${ctx.reason ?? "generic"}`)}
              {ctx.reason && ctx.reason !== "not_in_pipeline" && (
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
      {shown.length ? (
        <ul className="grid gap-2">
          {[...upcoming, ...past].map((iv) => {
            const Icon = MEETING_ICON[iv.meeting];
            const started = new Date(iv.starts_at).getTime() <= now;
            const open = iv.status === "scheduled";
            const link = iv.location_or_link?.startsWith("https://") ? iv.location_or_link : null;
            const items = [
              ...(started ? [] : [{ label: t("reschedule"), onSelect: () => setEditing(iv) }]),
              ...(started ? [{ label: t("markDone"), onSelect: () => void close(iv, "completed") }, { label: t("markNoShow"), onSelect: () => void close(iv, "no_show") }] : []),
              { label: t("cancel"), onSelect: () => cancel(iv), destructive: true },
            ];
            return (
              <li key={iv.id} className={`grid gap-1.5 rounded-md border p-3 ${open ? "" : "bg-surface-subtle"}`}>
                <div className="flex items-start gap-2">
                  <div className="grid min-w-0 flex-1 gap-0.5">
                    <p className="text-sm font-medium">
                      <time dateTime={iv.starts_at}>{day.format(new Date(iv.starts_at))}</time>
                      {" · "}
                      {time.formatRange(new Date(iv.starts_at), new Date(iv.ends_at))}
                    </p>
                    <p className="text-sm break-words text-muted-foreground">
                      {iv.title}
                      {" · "}
                      {iv.job_title}
                    </p>
                  </div>
                  {!open && <StatusBadge icon={CLOSED_ICON[iv.status as keyof typeof CLOSED_ICON]} label={t(`status.${iv.status}`)} tone="muted" />}
                  {open && iv.can_edit && <RowMenu name={iv.title} items={items} />}
                </div>
                <p className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-sm">
                  <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span>{t(`meeting.${iv.meeting}`)}</span>
                  {link && open ? (
                    <a href={link} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center gap-1 font-medium text-primary-text underline-offset-2 hover:underline sm:min-h-0">
                      {t("join")}
                      <ExternalLinkIcon className="size-3.5" aria-hidden />
                      <span className="sr-only">{t("opensNewTab")}</span>
                    </a>
                  ) : (
                    iv.location_or_link && !link && <span className="break-words text-muted-foreground">· {iv.location_or_link}</span>
                  )}
                </p>
                <p className="text-xs break-words text-muted-foreground">
                  {iv.interviewers.length ? t("with", { names: iv.interviewers.map((p) => p.name).join(", ") }) : t("noInterviewers")}
                  {" · "}
                  {t("by", { name: iv.organizer_name })}
                  {!iv.on_calendar && ` · ${t("notOnCalendar")}`}
                </p>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">{t("none")}</p>
      )}
      {editing && (
        <ScheduleSheet
          key={editing === "new" ? "new" : editing.id}
          candidateId={candidateId}
          name={name}
          entries={entries}
          timezone={timezone}
          ctx={ctx}
          now={now}
          interview={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onDone={load}
        />
      )}
    </div>
  );
}

function ScheduleSheet({ candidateId, name, entries, timezone, ctx, now, interview, onClose, onDone }: { candidateId: string; name: string; entries: Entry[]; timezone: string; ctx: Context; now: number; interview: Interview | null; onClose: () => void; onDone: () => void }) {
  const t = useTranslations("interview");
  const errorText = useErrorText();
  const firstJob = interview?.job_id ?? (entries.length === 1 ? entries[0].job_id : "");
  const jobTitle = (id: string) => entries.find((e) => e.job_id === id)?.job_title ?? "";
  const tomorrow = toWall(new Date(now + 86_400_000).toISOString(), timezone).date;
  const start = interview ? toWall(interview.starts_at, timezone) : { date: tomorrow, time: "10:00" };
  const [jobId, setJobId] = useState(firstJob);
  const [title, setTitle] = useState(interview?.title ?? (firstJob ? t("defaultTitle", { name, job: jobTitle(firstJob) }) : t("defaultTitleNoJob", { name })));
  const [titleTouched, setTitleTouched] = useState(!!interview);
  const [date, setDate] = useState(start.date);
  const [clock, setClock] = useState(start.time);
  const [duration, setDuration] = useState(interview ? Math.round((new Date(interview.ends_at).getTime() - new Date(interview.starts_at).getTime()) / 60000) : 45);
  const [people, setPeople] = useState<string[]>(interview?.interviewers.map((p) => p.id) ?? []);
  const members = useMembers();
  const [meeting, setMeeting] = useState<Meeting>(interview?.meeting ?? ctx.meetings[0] ?? "phone");
  const video = meeting === "google_meet" || meeting === "teams";
  const [location, setLocation] = useState(interview && !video ? (interview.location_or_link ?? "") : "");
  const [notes, setNotes] = useState(interview?.notes ?? "");
  const [invite, setInvite] = useState(interview ? interview.invite_candidate : ctx.candidate_email);
  const [busy, setBusy] = useState<Schemas["Availability"] | null>(null);
  const [errors, setErrors] = useState<{ job?: string; title?: string; when?: string; location?: string; form?: string }>({});
  const [pending, setPending] = useState(false);
  const meetings = interview ? [interview.meeting] : ctx.meetings;


  // Who's taken at the chosen time: booked here, or busy on their calendar when it's visible.
  const startsAt = date && clock ? toInstant(date, clock, timezone) : null;
  const peopleKey = people.join(",");
  useEffect(() => {
    let live = true;
    if (!startsAt || !peopleKey) return;
    const timer = setTimeout(() => {
      void api
        .POST("/candidates/{candidate_id}/interviews/availability", { params: { path: { candidate_id: candidateId } }, body: { starts_at: startsAt, duration_minutes: duration, interviewer_ids: peopleKey.split(","), exclude: interview?.id ?? null } })
        .then(({ data }) => live && setBusy(data ?? null));
    }, 300);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [candidateId, startsAt, duration, peopleKey, interview?.id]);
  const busyIds = new Set(peopleKey && busy ? busy.busy : []);

  async function submit(ev: React.FormEvent) {
    ev.preventDefault();
    const needsPlace = meeting === "link" || meeting === "in_person";
    const next = {
      job: jobId ? undefined : t("required"),
      title: title.trim() ? undefined : t("required"),
      when: !startsAt ? t("required") : !interview && new Date(startsAt).getTime() < now ? t("inPast") : undefined,
      location: needsPlace && !location.trim() ? t("required") : meeting === "link" && !location.trim().startsWith("https://") ? t("httpsOnly") : undefined,
    };
    setErrors(next);
    if (next.job || next.title || next.when || next.location || !startsAt) return;
    setPending(true);
    const body = { job_id: jobId, title: title.trim(), starts_at: startsAt, duration_minutes: duration, interviewer_ids: people, meeting, location: video ? null : location.trim() || null, notes, invite_candidate: invite };
    const { data, error } = interview
      ? await api.PUT("/interviews/{interview_id}", { params: { path: { interview_id: interview.id } }, body })
      : await api.POST("/candidates/{candidate_id}/interviews", { params: { path: { candidate_id: candidateId } }, body });
    setPending(false);
    if (!data) return setErrors({ form: errorText(error) });
    toast.success(interview ? t("moved") : t("booked"));
    onDone();
    onClose();
  }

  return (
    <FormSheet open onOpenChange={(o) => !o && onClose()} title={interview ? t("reschedule") : t("schedule")} description={t("sheetBody")} submitLabel={interview ? t("saveMove") : t("book")} pending={pending} onSubmit={submit}>
      <div className="grid gap-1.5">
        <Label htmlFor="iv-job">{t("job")}</Label>
        <Select
          id="iv-job"
          value={jobId}
          disabled={!!interview}
          aria-invalid={!!errors.job}
          aria-describedby={errors.job ? "iv-job-error" : undefined}
          onChange={(e) => {
            setJobId(e.target.value);
            if (!titleTouched) setTitle(t("defaultTitle", { name, job: jobTitle(e.target.value) }));
          }}
        >
          <option value="">{t("pickJob")}</option>
          {entries.map((e) => (
            <option key={e.job_id} value={e.job_id}>
              {e.job_title}
            </option>
          ))}
        </Select>
        <FieldError id="iv-job-error" text={errors.job} />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="iv-title">{t("title")}</Label>
        <Input
          id="iv-title"
          maxLength={200}
          value={title}
          aria-invalid={!!errors.title}
          aria-describedby={errors.title ? "iv-title-error" : undefined}
          onChange={(e) => {
            setTitle(e.target.value);
            setTitleTouched(true);
          }}
        />
        <FieldError id="iv-title-error" text={errors.title} />
      </div>
      <fieldset className="grid gap-1.5">
        <legend className="mb-1.5 text-sm font-medium">{t("when")}</legend>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-[minmax(0,1fr)_8rem_8rem]">
          <div className="col-span-2 grid gap-1.5 sm:col-span-1">
            <Label htmlFor="iv-date" className="text-xs text-muted-foreground">
              {t("date")}
            </Label>
            <Input id="iv-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} aria-invalid={!!errors.when} aria-describedby={errors.when ? "iv-when-error" : "iv-tz"} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="iv-time" className="text-xs text-muted-foreground">
              {t("start")}
            </Label>
            <Input id="iv-time" type="time" step={300} value={clock} onChange={(e) => setClock(e.target.value)} aria-invalid={!!errors.when} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="iv-duration" className="text-xs text-muted-foreground">
              {t("duration")}
            </Label>
            <Select id="iv-duration" value={duration} onChange={(e) => setDuration(Number(e.target.value))}>
              {[...new Set([...DURATIONS, duration])].sort((a, b) => a - b).map((m) => (
                <option key={m} value={m}>
                  {t("minutes", { count: m })}
                </option>
              ))}
            </Select>
          </div>
        </div>
        <p id="iv-tz" className="text-xs text-muted-foreground">
          {t("timezone", { tz: timezone })}
        </p>
        <FieldError id="iv-when-error" text={errors.when} />
      </fieldset>
      <PeoplePicker members={members} value={people} onChange={setPeople} busy={busyIds} />
      {busy && peopleKey && !busy.calendar_checked && <p className="-mt-2 text-xs text-muted-foreground">{t("onlyBookedHere")}</p>}
      <MeetingFields
        id="iv"
        meetings={meetings}
        meeting={meeting}
        onMeeting={setMeeting}
        fixed={!!interview}
        location={location}
        onLocation={setLocation}
        error={errors.location}
        hint={interview ? t("linkKept") : t("linkMade", { kind: t(`meeting.${meeting}`) })}
      />
      <div className="grid gap-1.5">
        <Label htmlFor="iv-notes">{t("notes")}</Label>
        <Textarea id="iv-notes" rows={4} maxLength={5000} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </div>
      <label className="flex min-h-11 items-start gap-3">
        <input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={invite} disabled={!ctx.candidate_email} onChange={(e) => setInvite(e.target.checked)} />
        <span className="grid gap-0.5 text-sm">
          <span>{t("invite", { name })}</span>
          {!ctx.candidate_email && <span className="text-xs text-muted-foreground">{t("noEmail")}</span>}
        </span>
      </label>
      {errors.form && (
        <p role="alert" className="text-sm text-danger">
          {errors.form}
        </p>
      )}
    </FormSheet>
  );
}

export function FieldError({ id, text }: { id: string; text?: string }) {
  if (!text) return null;
  return (
    <p id={id} className="text-sm text-danger">
      {text}
    </p>
  );
}

export function useMembers() {
  const [members, setMembers] = useState<Schemas["Member"][] | null>(null);
  useEffect(() => {
    void api.GET("/members").then(({ data }) => setMembers((data ?? []).filter((m) => m.status === "active")));
  }, []);
  return members;
}

export function PeoplePicker({ members, value, onChange, busy }: { members: Schemas["Member"][] | null; value: string[]; onChange: (ids: string[]) => void; busy?: Set<string> }) {
  const t = useTranslations("interview");
  return (
    <fieldset className="grid gap-1.5">
      <legend className="mb-1.5 text-sm font-medium">{t("interviewers")}</legend>
      {members === null ? (
        <div className="skeleton h-11 rounded-md" aria-busy="true" />
      ) : (
        <ul className="grid max-h-56 gap-0.5 overflow-y-auto rounded-md border p-1">
          {members.map((m) => (
            <li key={m.user_id}>
              <label className="flex min-h-11 cursor-pointer items-center gap-3 rounded-sm px-2 hover:bg-surface-subtle">
                <input type="checkbox" className="size-4 accent-primary" checked={value.includes(m.user_id)} onChange={() => onChange(value.includes(m.user_id) ? value.filter((x) => x !== m.user_id) : [...value, m.user_id])} />
                <span className="min-w-0 flex-1 truncate text-sm">{m.full_name || m.email}</span>
                {busy?.has(m.user_id) && (
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-warning">
                    <CircleAlertIcon className="size-3.5" aria-hidden />
                    {t("busy")}
                  </span>
                )}
              </label>
            </li>
          ))}
        </ul>
      )}
    </fieldset>
  );
}

// How they'll meet, and the link, place or number when the calendar doesn't make one.
export function MeetingFields({ id, meetings, meeting, onMeeting, fixed, location, onLocation, error, hint }: { id: string; meetings: Meeting[]; meeting: Meeting; onMeeting: (m: Meeting) => void; fixed?: boolean; location: string; onLocation: (v: string) => void; error?: string; hint: string }) {
  const t = useTranslations("interview");
  const video = meeting === "google_meet" || meeting === "teams";
  const placeLabel = meeting === "link" ? t("linkLabel") : meeting === "in_person" ? t("placeLabel") : t("phoneLabel");
  return (
    <fieldset className="grid gap-1.5">
      <legend className="mb-1.5 text-sm font-medium">{t("how")}</legend>
      <div className="grid gap-1 sm:grid-cols-2">
        {meetings.map((m) => {
          const Icon = MEETING_ICON[m];
          return (
            <label key={m} className="flex min-h-11 cursor-pointer items-center gap-3 rounded-md border px-3 has-[:checked]:border-primary has-[:disabled]:cursor-default">
              <input type="radio" name={`${id}-meeting`} className="size-4 accent-primary" value={m} checked={meeting === m} disabled={fixed} onChange={() => onMeeting(m)} />
              <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="text-sm">{t(`meeting.${m}`)}</span>
            </label>
          );
        })}
      </div>
      {video ? (
        <p className="text-xs text-muted-foreground">{hint}</p>
      ) : (
        <div className="mt-2 grid gap-1.5">
          <Label htmlFor={`${id}-place`}>{placeLabel}</Label>
          <Input id={`${id}-place`} type={meeting === "link" ? "url" : meeting === "phone" ? "tel" : "text"} maxLength={500} value={location} onChange={(e) => onLocation(e.target.value)} aria-invalid={!!error} aria-describedby={error ? `${id}-place-error` : undefined} placeholder={meeting === "link" ? "https://" : undefined} />
          <FieldError id={`${id}-place-error`} text={error} />
        </div>
      )}
    </fieldset>
  );
}
