"use client";

import { useState } from "react";
import Script from "next/script";
import { useTranslations } from "next-intl";
import { CircleCheckIcon, Loader2Icon } from "lucide-react";
import type { Schemas } from "api-client";
import { Field } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";

type Job = Schemas["PublicJobDetail"];
// The fields go as one JSON part next to the file (the API's ApplyIn; the schema shows it as a
// string, so its shape is written out here).
type ApplyData = { full_name: string; email: string; phone: string | null; answers: Record<string, string>; consent: boolean; ref: string | null; website: string; turnstile_token: string | null };
type Errors = Partial<Record<"full_name" | "email" | "resume" | "consent" | `q_${string}` | "form", string>>;

declare global {
  interface Window {
    turnstile?: { reset: () => void };
  }
}

const RESUME = ".pdf,.docx,.jpg,.jpeg,.png,.webp";
const MAX_MB = 10;

// No sign-up needed (PRD §6.7): name, email, phone, resume, the job's questions, and consent
// linked to the workspace's privacy notice. Candidates are told AI helps rank them (§7.8).
export function ApplyForm({ slug, job, refToken }: { slug: string; job: Job; refToken?: string }) {
  const t = useTranslations("careers.apply");
  const [errors, setErrors] = useState<Errors>({});
  const [pending, setPending] = useState(false);
  const [done, setDone] = useState(false);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const text = (k: string) => String(fd.get(k) ?? "").trim();
    const file = fd.get("resume");
    const found: Errors = {};
    if (!text("full_name")) found.full_name = t("required");
    if (!/^\S+@\S+\.\S+$/.test(text("email"))) found.email = t("emailInvalid");
    if (!(file instanceof File) || file.size === 0) found.resume = t("required");
    else if (file.size > MAX_MB * 1024 * 1024) found.resume = t("tooLarge", { mb: MAX_MB });
    for (const q of job.questions) if (q.required && !text(`q_${q.id}`)) found[`q_${q.id}`] = t("required");
    if (fd.get("consent") !== "on") found.consent = t("consentRequired");
    setErrors(found);
    if (Object.keys(found).length) return;

    const data: ApplyData = {
      full_name: text("full_name"),
      email: text("email"),
      phone: text("phone") || null,
      answers: Object.fromEntries(job.questions.map((q) => [q.id, text(`q_${q.id}`)]).filter(([, a]) => a)),
      consent: true,
      ref: refToken ?? null,
      website: text("website"),
      turnstile_token: text("cf-turnstile-response") || null,
    };
    setPending(true);
    const { response, error } = await api.POST("/public/careers/{slug}/jobs/{job_slug}/apply", {
      params: { path: { slug, job_slug: job.slug } },
      body: { data: JSON.stringify(data), resume: "" },
      bodySerializer: () => {
        const out = new FormData();
        out.set("data", JSON.stringify(data));
        out.set("resume", file as File);
        return out;
      },
    });
    setPending(false);
    if (response.ok) return setDone(true);
    window.turnstile?.reset();
    const code = (error as { detail?: unknown } | undefined)?.detail;
    const known = ["too_many", "bot_check", "unsupported_type", "too_large", "answer_required", "consent_required"];
    setErrors({ form: typeof code === "string" && known.includes(code) ? t(`errors.${code}`) : t("errors.generic") });
  }

  if (done) {
    return (
      <section aria-live="polite" className="grid justify-items-center gap-2 rounded-lg border bg-surface p-6 text-center">
        <CircleCheckIcon className="size-8 text-success" aria-hidden />
        <h2 className="text-base font-semibold">{t("doneTitle")}</h2>
        <p className="text-sm text-muted-foreground">{t("doneBody", { company: job.company })}</p>
      </section>
    );
  }

  const textarea = "w-full rounded-md border border-input bg-surface px-3 py-2 text-sm outline-none placeholder:text-subtle-foreground focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-primary/15 aria-invalid:border-danger pointer-coarse:text-base";
  return (
    <section aria-labelledby="apply-title" className="grid gap-4 rounded-lg border bg-surface p-5 lg:sticky lg:top-6">
      <h2 id="apply-title" className="text-base font-semibold">
        {t("title")}
      </h2>
      {job.referred && <p className="text-sm text-muted-foreground">{t("referred")}</p>}
      <form onSubmit={submit} noValidate className="grid gap-4">
        <Field id="apply-name" name="full_name" label={t("name")} autoComplete="name" maxLength={200} required error={errors.full_name} />
        <Field id="apply-email" name="email" type="email" label={t("email")} autoComplete="email" maxLength={254} required error={errors.email} />
        <Field id="apply-phone" name="phone" type="tel" label={t("phone")} hint={t("optional")} autoComplete="tel" maxLength={40} />
        <div className="grid gap-1.5">
          <Label htmlFor="apply-resume">{t("resume")}</Label>
          <input id="apply-resume" name="resume" type="file" accept={RESUME} required aria-invalid={!!errors.resume} aria-describedby="apply-resume-below" className="min-h-11 w-full rounded-md border border-input bg-surface px-3 py-2 text-sm file:me-3 file:rounded file:border-0 file:bg-surface-subtle file:px-3 file:py-1 file:text-sm aria-invalid:border-danger" />
          <p id="apply-resume-below" className={errors.resume ? "text-xs text-danger" : "text-xs text-muted-foreground"}>
            {errors.resume ?? t("resumeHint", { mb: MAX_MB })}
          </p>
        </div>
        {job.questions.map((q) => {
          const err = errors[`q_${q.id}`];
          return (
            <div key={q.id} className="grid gap-1.5">
              <Label htmlFor={`apply-q-${q.id}`}>
                {q.label}
                {!q.required && <span className="font-normal text-muted-foreground"> {t("optionalInline")}</span>}
              </Label>
              <textarea id={`apply-q-${q.id}`} name={`q_${q.id}`} rows={3} maxLength={2000} aria-invalid={!!err} aria-describedby={err ? `apply-q-${q.id}-error` : undefined} className={textarea} />
              {err && (
                <p id={`apply-q-${q.id}-error`} className="text-xs text-danger">
                  {err}
                </p>
              )}
            </div>
          );
        })}
        {/* Hidden from people (and screen readers); bots fill it in. */}
        <div aria-hidden className="absolute -left-[9999px] h-px w-px overflow-hidden">
          <label htmlFor="apply-website">Website</label>
          <input id="apply-website" name="website" type="text" tabIndex={-1} autoComplete="off" />
        </div>
        <p className="rounded-md bg-surface-subtle p-3 text-xs text-muted-foreground">{job.ai_notice_text ?? t("aiNotice")}</p>
        <div className="grid gap-1">
          <label className="flex min-h-11 items-start gap-3 text-sm">
            <input type="checkbox" name="consent" className="mt-0.5 size-4 shrink-0 accent-primary" aria-invalid={!!errors.consent} aria-describedby={errors.consent ? "apply-consent-error" : undefined} />
            <span>
              {t.rich("consent", {
                company: job.company,
                notice: (chunks) => (
                  <a href={job.privacy_notice_url} target="_blank" rel="noopener noreferrer" className="font-medium text-primary-text underline underline-offset-2">
                    {chunks}
                  </a>
                ),
              })}
            </span>
          </label>
          {errors.consent && (
            <p id="apply-consent-error" className="text-xs text-danger">
              {errors.consent}
            </p>
          )}
        </div>
        {job.turnstile_site_key && (
          <>
            <Script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer />
            <div className="cf-turnstile" data-sitekey={job.turnstile_site_key} />
          </>
        )}
        {errors.form && (
          <p role="alert" className="text-sm text-danger">
            {errors.form}
          </p>
        )}
        <Button type="submit" size="lg" disabled={pending}>
          {pending && <Loader2Icon className="animate-spin" aria-hidden />}
          {t("submit")}
        </Button>
      </form>
    </section>
  );
}
