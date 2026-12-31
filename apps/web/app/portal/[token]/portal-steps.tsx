"use client";

import { useState, useSyncExternalStore } from "react";
import { useLocale, useTranslations } from "next-intl";
import { CalendarCheckIcon, CircleCheckIcon, ExternalLinkIcon, Loader2Icon, MapPinIcon, PhoneIcon, VideoIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { Field } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";

type View = Schemas["PortalView"];
// The details go as one JSON part next to the optional file (the API's PortalDetailsIn).
type DetailsData = { full_name: string; email: string | null; phone: string | null; current_title: string | null; current_company: string | null; link: string | null; consent: boolean };
const RESUME = ".pdf,.docx,.jpg,.jpeg,.png,.webp";
const MAX_MB = 10;
const MEETING_ICON = { google_meet: VideoIcon, teams: VideoIcon, link: VideoIcon, in_person: MapPinIcon, phone: PhoneIcon } as const;

// Times show in the visitor's own timezone, known only in the browser (null while rendering on
// the server, so nothing is shown in the wrong zone).
const noop = () => () => {};
function useBrowserZone() {
  return useSyncExternalStore(noop, () => Intl.DateTimeFormat().resolvedOptions().timeZone, () => null);
}

function useErrorText() {
  const t = useTranslations("portalPublic.errors");
  return (error: unknown) => {
    const key = (error as { detail?: unknown } | undefined)?.detail;
    return typeof key === "string" && t.has(key as "generic") ? t(key as "generic") : t("generic");
  };
}

// The candidate's steps (PRD §15): each one done here tells the recruiter.
export function PortalSteps({ token, initial }: { token: string; initial: View }) {
  const t = useTranslations("portalPublic");
  const [view, setView] = useState(initial);
  const steps = [view.details, view.assessment, view.interview].filter(Boolean).length;
  const done = view.state === "completed";
  return (
    <div className="grid gap-4">
      <p className="text-sm">{done ? t("allDone", { name: view.first_name }) : t("intro", { name: view.first_name, count: steps })}</p>
      {view.details && <DetailsStep token={token} view={view} onDone={setView} />}
      {view.assessment && <AssessmentStep token={token} view={view} onDone={setView} />}
      {view.interview && <InterviewStep token={token} view={view} onDone={setView} />}
    </div>
  );
}

function Step({ title, done, children }: { title: string; done: boolean; children: React.ReactNode }) {
  const t = useTranslations("portalPublic");
  return (
    <section className="grid gap-3 rounded-lg border bg-surface p-5">
      <h2 className="flex items-center gap-2 text-base font-semibold">
        {done && <CircleCheckIcon className="size-5 text-success" aria-hidden />}
        {title}
        {done && <span className="sr-only">{t("doneSr")}</span>}
      </h2>
      {children}
    </section>
  );
}

function DetailsStep({ token, view, onDone }: { token: string; view: View; onDone: (v: View) => void }) {
  const t = useTranslations("portalPublic");
  const errorText = useErrorText();
  const d = view.details!;
  const [errors, setErrors] = useState<Partial<Record<"full_name" | "email" | "resume" | "consent" | "form", string>>>({});
  const [pending, setPending] = useState(false);

  if (d.done)
    return (
      <Step title={t("details")} done>
        <p className="text-sm text-muted-foreground">{t("detailsDone")}</p>
      </Step>
    );

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const text = (k: string) => String(fd.get(k) ?? "").trim();
    const file = fd.get("resume");
    const found: typeof errors = {};
    if (!text("full_name")) found.full_name = t("required");
    if (text("email") && !/^\S+@\S+\.\S+$/.test(text("email"))) found.email = t("emailInvalid");
    if (file instanceof File && file.size > MAX_MB * 1024 * 1024) found.resume = t("tooLarge", { mb: MAX_MB });
    if (fd.get("consent") !== "on") found.consent = t("consentRequired");
    setErrors(found);
    if (Object.keys(found).length) return;
    const data: DetailsData = { full_name: text("full_name"), email: text("email") || null, phone: text("phone") || null, current_title: text("current_title") || null, current_company: text("current_company") || null, link: text("link") || null, consent: true };
    setPending(true);
    const { data: next, error } = await api.POST("/public/portal/{token}/details", {
      params: { path: { token } },
      body: { data: JSON.stringify(data) },
      bodySerializer: () => {
        const out = new FormData();
        out.set("data", JSON.stringify(data));
        if (file instanceof File && file.size) out.set("resume", file);
        return out;
      },
    });
    setPending(false);
    if (!next) return setErrors({ form: errorText(error) });
    onDone(next);
  }

  return (
    <Step title={t("details")} done={false}>
      <p className="text-sm text-muted-foreground">{t("detailsBody")}</p>
      <form onSubmit={submit} noValidate className="grid gap-4">
        <Field id="pt-name" name="full_name" label={t("name")} autoComplete="name" maxLength={200} required defaultValue={d.full_name} error={errors.full_name} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field id="pt-email" name="email" type="email" label={t("email")} hint={t("keepHint")} autoComplete="email" maxLength={254} error={errors.email} />
          <Field id="pt-phone" name="phone" type="tel" label={t("phone")} hint={t("keepHint")} autoComplete="tel" maxLength={30} />
          <Field id="pt-title" name="current_title" label={t("title")} autoComplete="organization-title" maxLength={200} defaultValue={d.current_title ?? ""} />
          <Field id="pt-company" name="current_company" label={t("company")} autoComplete="organization" maxLength={200} defaultValue={d.current_company ?? ""} />
        </div>
        <Field id="pt-link" name="link" type="url" label={t("link")} hint={t("optional")} maxLength={500} placeholder="https://" />
        <div className="grid gap-1.5">
          <Label htmlFor="pt-resume">{t("resume")}</Label>
          <input id="pt-resume" name="resume" type="file" accept={RESUME} aria-invalid={!!errors.resume} aria-describedby="pt-resume-below" className="min-h-11 w-full rounded-md border border-input bg-surface px-3 py-2 text-sm file:me-3 file:rounded file:border-0 file:bg-surface-subtle file:px-3 file:py-1 file:text-sm aria-invalid:border-danger" />
          <p id="pt-resume-below" className={errors.resume ? "text-xs text-danger" : "text-xs text-muted-foreground"}>
            {errors.resume ?? t("resumeHint", { mb: MAX_MB })}
          </p>
        </div>
        <p className="rounded-md bg-surface-subtle p-3 text-xs text-muted-foreground">{view.ai_notice_text ?? t("aiNotice")}</p>
        <div className="grid gap-1">
          <label className="flex min-h-11 items-start gap-3 text-sm">
            <input type="checkbox" name="consent" className="mt-0.5 size-4 shrink-0 accent-primary" aria-invalid={!!errors.consent} aria-describedby={errors.consent ? "pt-consent-error" : undefined} />
            <span>
              {view.privacy_notice_url
                ? t.rich("consent", {
                    company: view.company,
                    notice: (chunks) => (
                      <a href={view.privacy_notice_url!} target="_blank" rel="noreferrer" className="font-medium text-primary-text underline underline-offset-2">
                        {chunks}
                      </a>
                    ),
                  })
                : t("consentPlain", { company: view.company })}
            </span>
          </label>
          {errors.consent && (
            <p id="pt-consent-error" className="text-xs text-danger">
              {errors.consent}
            </p>
          )}
        </div>
        {errors.form && (
          <p role="alert" className="text-sm text-danger">
            {errors.form}
          </p>
        )}
        <div>
          <Button type="submit" disabled={pending}>
            {pending && <Loader2Icon className="animate-spin" aria-hidden />}
            {t("saveDetails")}
          </Button>
        </div>
      </form>
    </Step>
  );
}

function AssessmentStep({ token, view, onDone }: { token: string; view: View; onDone: (v: View) => void }) {
  const t = useTranslations("portalPublic");
  const errorText = useErrorText();
  const a = view.assessment!;
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string>();
  const name = a.name || t("assessment");

  async function finished() {
    setPending(true);
    const { data, error: err } = await api.POST("/public/portal/{token}/assessment", { params: { path: { token } } });
    setPending(false);
    if (!data) return setError(errorText(err));
    onDone(data);
  }

  return (
    <Step title={name} done={a.done}>
      {a.done ? (
        <p className="text-sm text-muted-foreground">{t("assessmentDone")}</p>
      ) : (
        <>
          <p className="text-sm text-muted-foreground">{t("assessmentBody", { name })}</p>
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="secondary">
              <a href={a.url} target="_blank" rel="noreferrer">
                {t("openAssessment")}
                <ExternalLinkIcon aria-hidden />
                <span className="sr-only">{t("opensNewTab")}</span>
              </a>
            </Button>
            <Button type="button" disabled={pending} onClick={() => void finished()}>
              {pending && <Loader2Icon className="animate-spin" aria-hidden />}
              {t("finished")}
            </Button>
          </div>
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
        </>
      )}
    </Step>
  );
}

function InterviewStep({ token, view, onDone }: { token: string; view: View; onDone: (v: View) => void }) {
  const t = useTranslations("portalPublic");
  const m = useTranslations("interview.meeting");
  const errorText = useErrorText();
  const locale = useLocale();
  const zone = useBrowserZone();
  const iv = view.interview!;
  const [chosen, setChosen] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string>();
  const Icon = MEETING_ICON[iv.meeting];
  const day = zone ? new Intl.DateTimeFormat(locale, { weekday: "long", day: "numeric", month: "long", timeZone: zone }) : null;
  const time = zone ? new Intl.DateTimeFormat(locale, { hour: "numeric", minute: "2-digit", timeZone: zone }) : null;
  const span = (a: string, b: string) => (day && time ? `${day.format(new Date(a))} · ${time.formatRange(new Date(a), new Date(b))}` : "");

  async function book(e: React.FormEvent) {
    e.preventDefault();
    if (!chosen) return setError(t("pickOne"));
    setPending(true);
    const { data, error: err } = await api.POST("/public/portal/{token}/slot", { params: { path: { token } }, body: { slot_id: chosen } });
    setPending(false);
    if (!data) return setError(errorText(err));
    onDone(data);
  }

  if (iv.booked) {
    const link = iv.booked.where?.startsWith("https://") ? iv.booked.where : null;
    return (
      <Step title={t("interview")} done>
        <p className="flex items-start gap-2 text-sm font-medium">
          <CalendarCheckIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
          {span(iv.booked.starts_at, iv.booked.ends_at)}
        </p>
        <p className="flex flex-wrap items-center gap-x-1.5 text-sm">
          <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
          {m(iv.meeting)}
          {link ? (
            <a href={link} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center gap-1 font-medium text-primary-text underline-offset-2 hover:underline">
              {t("join")}
              <ExternalLinkIcon className="size-3.5" aria-hidden />
              <span className="sr-only">{t("opensNewTab")}</span>
            </a>
          ) : (
            iv.booked.where && <span className="text-muted-foreground">· {iv.booked.where}</span>
          )}
        </p>
        <p className="text-sm text-muted-foreground">{t("invitationSent")}</p>
      </Step>
    );
  }

  return (
    <Step title={t("interview")} done={false}>
      <p className="flex flex-wrap items-center gap-x-1.5 text-sm text-muted-foreground">
        <Icon className="size-4 shrink-0" aria-hidden />
        {t("interviewBody", { minutes: iv.minutes, how: m(iv.meeting) })}
      </p>
      {iv.slots.length ? (
        <form onSubmit={book} className="grid gap-3">
          <fieldset className="grid gap-2">
            <legend className="sr-only">{t("pickOne")}</legend>
            {iv.slots.map((s) => (
              <label key={s.id} className="flex min-h-11 cursor-pointer items-center gap-3 rounded-md border px-3 py-2 has-[:checked]:border-primary">
                <input type="radio" name="slot" value={s.id} className="size-4 accent-primary" checked={chosen === s.id} onChange={() => setChosen(s.id)} />
                <span className="text-sm">{zone ? span(s.starts_at, s.ends_at) : <span className="skeleton inline-block h-4 w-48 rounded-sm" />}</span>
              </label>
            ))}
          </fieldset>
          {zone && <p className="text-xs text-muted-foreground">{t("yourZone", { zone })}</p>}
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
          <div>
            <Button type="submit" disabled={pending}>
              {pending && <Loader2Icon className="animate-spin" aria-hidden />}
              {t("book")}
            </Button>
          </div>
        </form>
      ) : (
        <p className="text-sm text-muted-foreground">{t("noTimes", { company: view.company })}</p>
      )}
    </Step>
  );
}
