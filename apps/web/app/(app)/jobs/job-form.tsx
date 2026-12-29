"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { ArrowLeftIcon, Loader2Icon } from "lucide-react";
import type { Schemas } from "api-client";
import { Field } from "@/components/form";
import { placeLabel } from "@/components/location-fields";
import { PageHeader } from "@/components/page-header";
import { MultiPicker, SearchBox, type Option } from "@/components/search-picker";
import { StageChip } from "@/components/stage-chip";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";

type Job = Schemas["Job"];
type JobIn = Schemas["JobIn"];

const STATUSES: JobIn["status"][] = ["draft", "open", "on_hold", "closed_filled", "closed_cancelled"];
const MODES = ["onsite", "hybrid", "remote"] as const;
// shortcut: a fixed list of launch-region currencies; take the workspace default when it's in /me.
const CURRENCIES = ["INR", "USD", "EUR", "GBP", "AED"];

type Draft = {
  title: string;
  title_id: string | null;
  description: string;
  exp_min: string;
  exp_max: string;
  work_mode: (typeof MODES)[number] | "";
  locations: Option[];
  openings: string;
  salary_min: string;
  salary_max: string;
  salary_currency: string;
  status: JobIn["status"];
  target_date: string;
  bu_id: string;
  team_id: string;
  owner_id: string;
  managers: Option[];
  must: Option[];
  nice: Option[];
  education: Option[];
  certifications: Option[];
  process_id: string;
  instructions: string;
};

const str = (n: number | null | undefined) => (n === null || n === undefined ? "" : String(n));
const num = (s: string) => (s.trim() === "" ? null : Number(s));
const tags = (labels: string[]) => labels.map((l) => ({ id: l, label: l }));

export function JobForm({
  job,
  onCancel,
  onDone,
  units,
  teams,
  members,
  processes,
  me,
  canSeePay,
  startProcess,
  startEvent,
}: {
  job: Job | null; // null: a new job, created on the first save
  onCancel?: () => void; // back to the job page, for an existing job
  onDone?: (saved: Job) => void;
  units: Schemas["BusinessUnit"][];
  teams: Schemas["Team"][];
  members: Schemas["Member"][];
  processes: Schemas["Process"][];
  me: string;
  canSeePay: boolean;
  startProcess?: string;
  startEvent?: string; // a new job started from an event joins it once created
}) {
  const t = useTranslations("jobs");
  const f = useTranslations("jobs.fields");
  const p = useTranslations("picker");
  const e = useTranslations("settings.errors");
  const locale = useLocale();
  const router = useRouter();
  const isNew = job === null;
  const readOnly = !isNew && !job.can_edit;
  const pay = isNew ? canSeePay : job.salary_visible;
  const people = members.filter((m) => m.status === "active");
  const name = (id: string) => people.find((m) => m.user_id === id)?.full_name ?? members.find((m) => m.user_id === id)?.full_name ?? "…";
  // Archived processes can't be picked, but a job already on one keeps showing it.
  const choices = processes.filter((x) => x.status !== "archived" || x.id === job?.process.id);

  const fromJob = (j: Job | null): Draft => ({
    title: j?.title ?? "",
    title_id: j?.title_id ?? null,
    description: j?.description ?? "",
    exp_min: str(j?.exp_min),
    exp_max: str(j?.exp_max),
    work_mode: j?.work_mode ?? "",
    locations: (j?.locations ?? []).map((pl) => ({ id: String(pl.id), label: placeLabel(pl, locale) })),
    openings: str(j?.openings ?? 1),
    salary_min: str(j?.salary_min),
    salary_max: str(j?.salary_max),
    salary_currency: j?.salary_currency ?? CURRENCIES[0],
    status: j?.status ?? "draft",
    target_date: j?.target_date ?? "",
    bu_id: j?.bu_id ?? units[0]?.id ?? "",
    team_id: j?.team_id ?? "",
    owner_id: j?.owner_id ?? me,
    managers: (j?.hiring_manager_ids ?? []).map((id) => ({ id, label: name(id) })),
    must: (j?.must_skills ?? []).map((s) => ({ id: s.id, label: s.label })),
    nice: (j?.nice_skills ?? []).map((s) => ({ id: s.id, label: s.label })),
    education: tags(j?.education ?? []),
    certifications: tags(j?.certifications ?? []),
    process_id: j?.process.id ?? (choices.some((x) => x.id === startProcess) ? startProcess! : (choices[0]?.id ?? "")),
    instructions: j?.additional_instructions ?? "",
  });

  const [draft, setDraft] = useState(() => fromJob(job));
  const [saving, setSaving] = useState(false);
  const [tried, setTried] = useState(false);
  const set = (change: Partial<Draft>) => setDraft((d) => ({ ...d, ...change }));

  const toBody = (d: Draft): JobIn => {
    const salary = pay && (d.salary_min.trim() || d.salary_max.trim());
    return {
      title: d.title.trim(),
      title_id: d.title_id,
      description: d.description.trim() || null,
      exp_min: num(d.exp_min),
      exp_max: num(d.exp_max),
      work_mode: d.work_mode || null,
      location_ids: d.locations.map((l) => Number(l.id)),
      openings: num(d.openings) ?? 1,
      salary_min: pay ? num(d.salary_min) : null,
      salary_max: pay ? num(d.salary_max) : null,
      salary_currency: salary ? d.salary_currency : null,
      status: d.status,
      target_date: d.target_date || null,
      bu_id: d.bu_id,
      team_id: d.team_id || null,
      owner_id: d.owner_id,
      hiring_manager_ids: d.managers.map((m) => m.id),
      must_skill_ids: d.must.map((s) => s.id),
      nice_skill_ids: d.nice.map((s) => s.id),
      education: d.education.map((x) => x.label),
      certifications: d.certifications.map((x) => x.label),
      process_id: d.process_id,
      additional_instructions: d.instructions.trim() || null,
    };
  };
  const dirty = useMemo(() => isNew || JSON.stringify(toBody(draft)) !== JSON.stringify(toBody(fromJob(job))), [draft, job]); // eslint-disable-line react-hooks/exhaustive-deps

  // Leaving with unsaved changes asks first.
  useEffect(() => {
    if (!dirty || readOnly) return;
    const warn = (ev: BeforeUnloadEvent) => ev.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty, readOnly]);

  // What a job needs past Draft (the API checks the same).
  const open = draft.status !== "draft";
  const exp = num(draft.exp_min) !== null && num(draft.exp_max) !== null;
  const errors: Partial<Record<"title" | "description" | "experience" | "locations" | "work_mode" | "range", string>> = {};
  if (!draft.title.trim()) errors.title = t("required");
  if (open && !draft.description.trim()) errors.description = t("required");
  if (open && !exp) errors.experience = t("required");
  if (exp && num(draft.exp_max)! < num(draft.exp_min)!) errors.range = t("invalid");
  if (open && draft.locations.length === 0) errors.locations = t("required");
  if (open && !draft.work_mode) errors.work_mode = t("required");
  const shown = tried ? errors : {};

  async function save() {
    setTried(true);
    if (Object.keys(errors).length) return toast.error(t("invalid"));
    setSaving(true);
    const body = toBody(draft);
    const res = isNew
      ? await api.POST("/jobs", { body })
      : await api.PUT("/jobs/{job_id}", { params: { path: { job_id: job.id } }, body });
    setSaving(false);
    if (!res.data) {
      const key = (res.error as { detail?: unknown } | undefined)?.detail;
      const message = res.response.status === 403 ? e("forbidden") : typeof key === "string" && e.has(key as "generic") ? e(key as "generic") : t("invalid");
      return toast.error(message);
    }
    if (isNew) {
      // shortcut: two calls, not one transaction; if this one fails the job exists outside the event and can be added from the event page.
      if (startEvent) {
        const added = await api.POST("/events/{event_id}/jobs", { params: { path: { event_id: startEvent } }, body: { job_id: res.data.id } });
        if (!added.response.ok) toast.error(t("eventAddFailed"));
      }
      toast.success(t("created", { title: res.data.title }));
      return router.replace(`/jobs/${res.data.id}`);
    }
    toast.success(t("saved"));
    onDone?.(res.data);
    router.refresh();
  }

  const process = processes.find((x) => x.id === draft.process_id);
  const unitTeams = teams.filter((tm) => !tm.bu_id || tm.bu_id === draft.bu_id);
  const textarea =
    "w-full rounded-md border border-input bg-surface px-3 py-2 text-sm outline-none placeholder:text-subtle-foreground focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-primary/15 disabled:opacity-50 aria-invalid:border-danger pointer-coarse:text-base";

  const searchTitles = async (q: string) =>
    ((await api.GET("/titles", { params: { query: { q } } })).data ?? []).map((x) => ({ id: x.id, label: x.label, detail: x.matched ? p("matched", { name: x.matched }) : null }));
  const searchSkills = async (q: string) =>
    ((await api.GET("/skills", { params: { query: { q } } })).data ?? []).map((x) => ({ id: x.id, label: x.label, detail: x.matched ? p("matched", { name: x.matched }) : null }));
  const searchPlaces = async (q: string) =>
    ((await api.GET("/places", { params: { query: { q } } })).data ?? []).map((x) => ({ id: String(x.id), label: placeLabel(x, locale), detail: x.timezone }));
  const searchPeople = (q: string) =>
    people.filter((m) => `${m.full_name} ${m.email}`.toLowerCase().includes(q.toLowerCase())).slice(0, 10).map((m) => ({ id: m.user_id, label: m.full_name || m.email, detail: m.role_name }));
  const freeText = (q: string) => [{ id: q, label: q, detail: p("add", { name: q }) }];
  // Must-have and nice-to-have can't share a skill.
  const notIn = (list: Option[]) => async (q: string) => (await searchSkills(q)).filter((o) => !list.some((x) => x.id === o.id));

  if (isNew && !choices.length) return <Blocked title={t("newTitle")} message={t("noProcess")} />;
  if (isNew && !units.length) return <Blocked title={t("newTitle")} message={t("noUnit")} />;

  const label = "text-xs font-medium tracking-wide text-subtle-foreground uppercase";
  const actions = !readOnly && (
    <div className="flex items-center gap-2">
      {dirty && (
        <span className="hidden text-sm text-muted-foreground sm:inline" role="status">
          {isNew ? t("notCreated") : t("unsaved")}
        </span>
      )}
      {isNew ? (
        <Button variant="ghost" asChild>
          <Link href="/jobs">{t("cancel")}</Link>
        </Button>
      ) : (
        <Button variant="ghost" disabled={saving} onClick={onCancel}>
          {dirty ? t("discard") : t("cancel")}
        </Button>
      )}
      <Button disabled={!dirty || saving} onClick={() => void save()}>
        {saving && <Loader2Icon className="animate-spin" aria-hidden />}
        {isNew ? t("create") : t("save")}
      </Button>
    </div>
  );

  return (
    <>
      {/* Save sits in the top bar, so it never needs scrolling to. */}
      <PageHeader title={isNew ? t("newTitle") : t("editing", { title: draft.title.trim() || job.title })} action={actions} />
      <div className="mx-auto grid w-full max-w-6xl gap-4 p-4 md:p-5 xl:p-6">
        {isNew && (
          <Link href="/jobs" className="inline-flex min-h-11 w-fit items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
            <ArrowLeftIcon className="size-4" aria-hidden />
            {t("back")}
          </Link>
        )}
        {readOnly && <p className="rounded-md border bg-surface-subtle p-3 text-sm text-muted-foreground">{t("readOnly")}</p>}
        {draft.status === "draft" && !readOnly && <p className="text-sm text-muted-foreground">{t("draftHint")}</p>}

        <fieldset disabled={readOnly} className="grid min-w-0 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_24rem]">
          {/* The role: what sourcing reads. */}
          <div className="grid min-w-0 gap-4 rounded-lg border bg-surface p-4 md:p-5">
            <h2 className={label}>{t("sections.role")}</h2>
            <div className="grid gap-1.5">
              <Label htmlFor="job-title">{f("title")}</Label>
              <SearchBox
                id="job-title"
                placeholder={f("titlePlaceholder")}
                text={draft.title}
                onText={(title) => set({ title, title_id: null })}
                onPick={(o) => set({ title: o.label.charAt(0).toUpperCase() + o.label.slice(1), title_id: o.id })} // ESCO names are lower case
                search={searchTitles}
                invalid={!!shown.title}
                describedBy="job-title-below"
              />
              <p id="job-title-below" className={shown.title ? "text-xs text-danger" : "text-xs text-muted-foreground"}>
                {shown.title ?? f("titleHint")}
              </p>
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="job-description">{f("description")}</Label>
              <textarea
                id="job-description"
                rows={7}
                maxLength={50000}
                placeholder={f("descriptionPlaceholder")}
                aria-invalid={!!shown.description}
                aria-describedby={shown.description ? "job-description-error" : undefined}
                value={draft.description}
                onChange={(ev) => set({ description: ev.target.value })}
                className={`${textarea} min-h-36`}
              />
              {shown.description && (
                <p id="job-description-error" className="text-xs text-danger">
                  {shown.description}
                </p>
              )}
            </div>
            <h2 className={`${label} mt-2`}>{t("sections.skills")}</h2>
            <MultiPicker id="job-must" label={f("must")} placeholder={f("skillsPlaceholder")} values={draft.must} onChange={(must) => set({ must })} search={notIn(draft.nice)} disabled={readOnly} />
            <MultiPicker id="job-nice" label={f("nice")} placeholder={f("skillsPlaceholder")} values={draft.nice} onChange={(nice) => set({ nice })} search={notIn(draft.must)} disabled={readOnly} />
            <div className="grid gap-4 sm:grid-cols-2">
              <MultiPicker id="job-education" label={f("education")} placeholder={f("educationPlaceholder")} values={draft.education} onChange={(education) => set({ education })} search={freeText} disabled={readOnly} max={20} />
              <MultiPicker id="job-certs" label={f("certifications")} placeholder={f("certificationsPlaceholder")} values={draft.certifications} onChange={(certifications) => set({ certifications })} search={freeText} disabled={readOnly} max={20} />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="job-instructions">{f("instructions")}</Label>
              <textarea id="job-instructions" rows={2} maxLength={5000} placeholder={f("instructionsPlaceholder")} value={draft.instructions} onChange={(ev) => set({ instructions: ev.target.value })} className={`${textarea} min-h-16`} />
            </div>
          </div>

          {/* Short facts in a narrow column. */}
          <div className="grid min-w-0 gap-4">
            <RailCard title={t("sections.status")}>
              <div className="grid grid-cols-2 gap-3">
                <div className="grid gap-1.5">
                  <Label htmlFor="job-status">{f("status")}</Label>
                  <Select id="job-status" value={draft.status} onChange={(ev) => set({ status: ev.target.value as Draft["status"] })}>
                    {STATUSES.map((s) => (
                      <option key={s} value={s}>
                        {t(`status.${s}`)}
                      </option>
                    ))}
                  </Select>
                </div>
                <Field id="job-openings" label={f("openings")} type="number" inputMode="numeric" min={1} max={10000} value={draft.openings} onChange={(ev) => set({ openings: ev.target.value })} />
              </div>
              <Field id="job-target" label={f("target")} type="date" value={draft.target_date} onChange={(ev) => set({ target_date: ev.target.value })} />
            </RailCard>

            <RailCard title={t("sections.where")}>
              <div className="grid grid-cols-2 gap-3">
                <Field id="job-exp-min" label={f("expMin")} type="number" inputMode="decimal" min={0} max={60} step={0.5} value={draft.exp_min} onChange={(ev) => set({ exp_min: ev.target.value })} error={shown.experience} />
                <Field id="job-exp-max" label={f("expMax")} type="number" inputMode="decimal" min={0} max={60} step={0.5} value={draft.exp_max} onChange={(ev) => set({ exp_max: ev.target.value })} error={shown.range ?? shown.experience} />
              </div>
              <MultiPicker id="job-locations" label={f("locations")} placeholder={f("locationsPlaceholder")} values={draft.locations} onChange={(locations) => set({ locations })} search={searchPlaces} error={shown.locations} disabled={readOnly} max={20} />
              <div className="grid gap-1.5">
                <Label htmlFor="job-mode">{f("workMode")}</Label>
                <Select id="job-mode" value={draft.work_mode} aria-invalid={!!shown.work_mode} onChange={(ev) => set({ work_mode: ev.target.value as Draft["work_mode"] })}>
                  <option value="">{f("workModeNone")}</option>
                  {MODES.map((m) => (
                    <option key={m} value={m}>
                      {t(`workMode.${m}`)}
                    </option>
                  ))}
                </Select>
                {shown.work_mode && <p className="text-xs text-danger">{shown.work_mode}</p>}
              </div>
            </RailCard>

            <RailCard title={t("sections.team")}>
              <div className="grid grid-cols-2 gap-3">
                <div className="grid min-w-0 gap-1.5">
                  <Label htmlFor="job-bu">{f("bu")}</Label>
                  <Select id="job-bu" value={draft.bu_id} onChange={(ev) => set({ bu_id: ev.target.value, team_id: "" })}>
                    {units.map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.parent_id ? `— ${u.name}` : u.name}
                      </option>
                    ))}
                  </Select>
                </div>
                <div className="grid min-w-0 gap-1.5">
                  <Label htmlFor="job-team">{f("team")}</Label>
                  <Select id="job-team" value={draft.team_id} onChange={(ev) => set({ team_id: ev.target.value })}>
                    <option value="">{f("noTeam")}</option>
                    {unitTeams.map((tm) => (
                      <option key={tm.id} value={tm.id}>
                        {tm.name}
                      </option>
                    ))}
                  </Select>
                </div>
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor="job-owner">{f("owner")}</Label>
                <Select id="job-owner" value={draft.owner_id} onChange={(ev) => set({ owner_id: ev.target.value })}>
                  {!people.some((m) => m.user_id === draft.owner_id) && <option value={draft.owner_id}>{name(draft.owner_id)}</option>}
                  {people.map((m) => (
                    <option key={m.user_id} value={m.user_id}>
                      {m.full_name || m.email}
                    </option>
                  ))}
                </Select>
              </div>
              <MultiPicker id="job-managers" label={f("managers")} placeholder={f("managersPlaceholder")} values={draft.managers} onChange={(managers) => set({ managers })} search={searchPeople} disabled={readOnly} max={20} />
            </RailCard>

            <RailCard title={t("sections.process")}>
              <div className="grid gap-1.5">
                <Label htmlFor="job-process">{f("process")}</Label>
                <Select id="job-process" value={draft.process_id} aria-describedby="job-process-hint" onChange={(ev) => set({ process_id: ev.target.value })}>
                  {choices.map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.name}
                    </option>
                  ))}
                </Select>
                <p id="job-process-hint" className="text-xs text-muted-foreground">
                  {!isNew && draft.process_id === job.process.id
                    ? job.process.version === job.process.latest_version
                      ? f("processVersion", { version: job.process.version })
                      : f("processNewer", { version: job.process.version, latest: job.process.latest_version })
                    : f("processHint")}
                </p>
              </div>
              {process && (
                <ol className="flex flex-wrap gap-1" aria-label={process.name}>
                  {process.stages.map((s) => (
                    <li key={s.id}>
                      <StageChip name={s.name} color={s.color} />
                    </li>
                  ))}
                </ol>
              )}
            </RailCard>

            {pay && (
              <RailCard title={t("sections.pay")} hint={f("salaryHint")}>
                <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_6rem] gap-3">
                  <Field id="job-salary-min" label={f("salaryMin")} type="number" inputMode="numeric" min={0} value={draft.salary_min} onChange={(ev) => set({ salary_min: ev.target.value })} />
                  <Field id="job-salary-max" label={f("salaryMax")} type="number" inputMode="numeric" min={0} value={draft.salary_max} onChange={(ev) => set({ salary_max: ev.target.value })} />
                  <div className="grid gap-1.5">
                    <Label htmlFor="job-currency">{f("currency")}</Label>
                    <Select id="job-currency" value={draft.salary_currency} onChange={(ev) => set({ salary_currency: ev.target.value })}>
                      {[...new Set([draft.salary_currency, ...CURRENCIES])].map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </Select>
                  </div>
                </div>
              </RailCard>
            )}
          </div>
        </fieldset>
        <p className="text-xs text-subtle-foreground">{t("credits")}</p>
      </div>
    </>
  );
}

function RailCard({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-3 rounded-lg border bg-surface p-4">
      <div>
        <h2 className="text-xs font-medium tracking-wide text-subtle-foreground uppercase">{title}</h2>
        {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
      </div>
      {children}
    </section>
  );
}

function Blocked({ title, message }: { title: string; message: string }) {
  const t = useTranslations("jobs");
  return (
    <>
      <PageHeader title={title} />
      <div className="mx-auto grid w-full max-w-3xl gap-4 p-4 md:p-5 xl:p-6">
        <p className="rounded-md border bg-surface-subtle p-3 text-sm text-muted-foreground">{message}</p>
        <Link href="/jobs" className="inline-flex min-h-11 w-fit items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
          <ArrowLeftIcon className="size-4" aria-hidden />
          {t("back")}
        </Link>
      </div>
    </>
  );
}
