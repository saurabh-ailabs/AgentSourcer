"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { CircleAlertIcon, FileSpreadsheetIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { cn } from "cn";
import { FormSheet } from "@/components/form-sheet";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import { ImportLine } from "./import-panel";

type Import = Schemas["ImportJob"];
type Field = NonNullable<Schemas["MappingIn"]["mapping"][number]>;
type Job = Schemas["Job"];
export type ImportTarget = { kind: "job"; jobId: string } | { kind: "event"; eventId: string; jobs: Job[] } | { kind: "bank" };

const FIELDS: Field[] = ["full_name", "first_name", "last_name", "email", "phone", "current_title", "current_company", "location", "experience_years", "linkedin", "website", "other_link", "note", "job"];
const XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const MAX_BYTES = 25 * 1024 * 1024;
const RESTING = new Set(["mapping", "ready", "done", "failed"]);

const mimeOf = (f: File) => ({ xlsx: XLSX, csv: "text/csv" })[f.name.split(".").pop()?.toLowerCase() ?? ""];

async function sha256(file: File) {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

// The import, one step at a time: pick the file (and, for an event, the job) → map columns →
// preview the checks → import in the background with progress (SSE) → what happened.
export function ImportSheet({
  target,
  initial,
  onChange,
  onClose,
  onReviewDuplicates,
}: {
  target: ImportTarget;
  initial?: Import;
  onChange: (i: Import) => void;
  onClose: () => void;
  onReviewDuplicates: (i: Import) => void;
}) {
  const t = useTranslations("imports");
  const [job, setJob] = useState(initial);
  const [file, setFile] = useState<File>();
  const [over, setOver] = useState(false);
  const [perRow, setPerRow] = useState(false); // event: a Job column instead of one job
  const [eventJob, setEventJob] = useState(target.kind === "event" ? (target.jobs[0]?.id ?? "") : "");
  const [mapping, setMapping] = useState<(Field | null)[]>(initial?.mapping ?? []);
  const [remap, setRemap] = useState(false);
  const [error, setError] = useState<string>();
  const [sending, setSending] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const stream = useRef<EventSource | null>(null);
  const changed = useRef(onChange);
  useEffect(() => {
    changed.current = onChange;
  });

  function show(i: Import) {
    setJob(i);
    if (i.mapping) setMapping(i.mapping);
    changed.current(i);
  }

  function follow(id: string) {
    stream.current?.close();
    const es = new EventSource(`/api/imports/${id}/events`);
    es.onmessage = (ev) => {
      const { status, processed } = JSON.parse(ev.data) as { status: Import["status"]; processed: number };
      setJob((j) => j && { ...j, status, processed });
      if (RESTING.has(status)) {
        es.close();
        void api.GET("/imports/{import_id}", { params: { path: { import_id: id } } }).then(({ data }) => data && show(data));
      }
    };
    es.onerror = () => es.close();
    stream.current = es;
  }

  useEffect(() => {
    if (initial && !RESTING.has(initial.status)) follow(initial.id);
    return () => stream.current?.close();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function pick(f?: File) {
    setError(undefined);
    if (!f) return;
    if (!mimeOf(f)) return setError(t("errors.unsupported_type"));
    if (f.size > MAX_BYTES) return setError(t("errors.too_large"));
    setFile(f);
  }

  async function upload() {
    if (!file) return setError(t("errors.noFile"));
    if (target.kind === "event" && !perRow && !eventJob) return setError(t("errors.noJob"));
    setSending(true);
    const where =
      target.kind === "job"
        ? { target: "job" as const, job_id: target.jobId }
        : target.kind === "event"
          ? { target: "event" as const, event_id: target.eventId, job_id: perRow ? null : eventJob }
          : { target: "bank" as const };
    const mime = mimeOf(file)!;
    const { data, error: err } = await api.POST("/imports", { body: { ...where, file: { filename: file.name.slice(0, 200), mime_type: mime, size_bytes: file.size, sha256: await sha256(file) } } });
    if (!data) {
      setSending(false);
      return setError(errorText(err));
    }
    const put = await fetch(data.upload_url, { method: "PUT", body: file, headers: { "Content-Type": mime } }).catch(() => null);
    const done = put?.ok ? (await api.POST("/imports/{import_id}/uploaded", { params: { path: { import_id: data.import_id } } })).data : undefined;
    setSending(false);
    if (!done) return setError(t("errors.upload_missing"));
    show(done);
    follow(done.id);
  }

  async function check() {
    if (!job) return;
    setSending(true);
    const { data, error: err } = await api.PUT("/imports/{import_id}/mapping", { params: { path: { import_id: job.id } }, body: { mapping } });
    setSending(false);
    if (!data) return setError(errorText(err));
    setError(undefined);
    setRemap(false);
    show(data);
    follow(data.id);
  }

  async function run() {
    if (!job) return;
    setSending(true);
    const { data, error: err } = await api.POST("/imports/{import_id}/run", { params: { path: { import_id: job.id } } });
    setSending(false);
    if (!data) return setError(errorText(err));
    show(data);
    follow(data.id);
  }

  async function failedRows() {
    if (!job) return;
    const { data } = await api.GET("/imports/{import_id}/failed-rows", { params: { path: { import_id: job.id } } });
    if (data) window.location.assign(data.url);
    else toast.error(t("errors.generic"));
  }

  // A 409 carries a short key in `detail`; anything else is a generic message.
  const errorText = (err: unknown) => {
    const code = (err as { detail?: unknown } | undefined)?.detail;
    return typeof code === "string" && t.has(`errors.${code}`) ? t(`errors.${code}` as "errors.generic") : t("errors.generic");
  };
  const status = job?.status;
  const step = !job ? "file" : status === "mapping" || (status === "ready" && remap) ? "map" : status === "ready" ? "preview" : status === "done" ? "done" : status === "failed" ? "failed" : "busy";
  const perRowJob = target.kind === "event" && (job ? job.target_job_id === null : perRow);
  const fields = FIELDS.filter((f) => f !== "job" || perRowJob);

  const action = {
    file: { label: t("upload"), go: upload },
    map: { label: t("check"), go: check },
    preview: { label: t("importRows", { count: job?.valid ?? 0 }), go: run },
    busy: { label: t("working"), go: async () => {} },
    done: { label: t("done"), go: async () => onClose() },
    failed: { label: t("again"), go: async () => setJob(undefined) },
  }[step];

  return (
    <FormSheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={t("title")}
      description={job?.filename ?? t(`targetBody.${target.kind}`)}
      submitLabel={action.label}
      pending={sending || step === "busy"}
      disabled={step === "preview" && !job?.valid}
      hideCancel={step === "done" || step === "failed"}
      onSubmit={(e) => {
        e.preventDefault();
        void action.go();
      }}
    >
      {error && (
        <p role="alert" className="flex items-start gap-2 rounded-md border border-danger/30 bg-danger-soft p-3 text-sm">
          <CircleAlertIcon className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden />
          {error}
        </p>
      )}

      {step === "file" && (
        <>
          {target.kind === "event" && (
            <fieldset className="grid gap-3">
              <legend className="mb-2 text-sm font-medium">{t("whichJob")}</legend>
              <label className="flex min-h-11 items-center gap-3 text-sm">
                <input type="radio" name="per-row" checked={!perRow} onChange={() => setPerRow(false)} className="size-4 accent-primary" />
                {t("oneJob")}
              </label>
              {!perRow && (
                <div className="ps-7">
                  <Label htmlFor="event-job" className="sr-only">
                    {t("oneJob")}
                  </Label>
                  <Select id="event-job" value={eventJob} onChange={(e) => setEventJob(e.target.value)}>
                    {target.jobs.map((j) => (
                      <option key={j.id} value={j.id}>
                        {j.title}
                      </option>
                    ))}
                  </Select>
                </div>
              )}
              <label className="flex min-h-11 items-center gap-3 text-sm">
                <input type="radio" name="per-row" checked={perRow} onChange={() => setPerRow(true)} className="size-4 accent-primary" />
                <span>
                  {t("jobColumn")}
                  <span className="block text-xs text-muted-foreground">{t("jobColumnBody")}</span>
                </span>
              </label>
            </fieldset>
          )}
          <div
            className={cn("grid justify-items-center gap-3 rounded-lg border border-dashed p-6 text-center transition-colors duration-(--duration-fast) ease-standard", over && "border-primary bg-primary-soft")}
            onDragOver={(e) => {
              e.preventDefault();
              setOver(true);
            }}
            onDragLeave={() => setOver(false)}
            onDrop={(e) => {
              e.preventDefault();
              setOver(false);
              pick(e.dataTransfer.files[0]);
            }}
          >
            <FileSpreadsheetIcon className="size-6 text-muted-foreground" aria-hidden />
            <p className="text-sm">{file ? <span className="font-medium break-all">{file.name}</span> : <span className="text-muted-foreground">{t("drop")}</span>}</p>
            <Button type="button" variant="secondary" onClick={() => input.current?.click()}>
              {file ? t("otherFile") : t("pick")}
            </Button>
            <p className="text-xs text-muted-foreground">{t("types")}</p>
            <a href="/api/imports/template" download className="text-sm font-medium underline-offset-4 hover:underline">
              {t("template")}
            </a>
            <input
              ref={input}
              type="file"
              accept=".xlsx,.csv"
              className="sr-only"
              tabIndex={-1}
              aria-hidden
              onChange={(e) => {
                pick(e.target.files?.[0]);
                e.target.value = "";
              }}
            />
          </div>
        </>
      )}

      {step === "map" && job?.headers && (
        <div className="grid gap-3">
          <p className="text-sm text-muted-foreground">{t("mapBody")}</p>
          <ul className="grid gap-2">
            {job.headers.map((h, i) => {
              const samples = (job.samples ?? []).map((r) => r[i]).filter(Boolean).slice(0, 2);
              return (
                <li key={i} className="grid gap-2 rounded-md border p-3 sm:grid-cols-[1fr_12rem] sm:items-center">
                  <div className="min-w-0">
                    <Label htmlFor={`col-${i}`} className="font-medium break-words">
                      {h || t("unnamed", { n: i + 1 })}
                    </Label>
                    {samples.length > 0 && <p className="truncate text-xs text-muted-foreground">{samples.join(" · ")}</p>}
                  </div>
                  <Select
                    id={`col-${i}`}
                    value={mapping[i] ?? ""}
                    onChange={(e) => {
                      const f = (e.target.value || null) as Field | null;
                      // A field goes to one column: taking it here frees the other column.
                      setMapping((m) => m.map((x, k) => (k === i ? f : x === f ? null : x)));
                    }}
                  >
                    <option value="">{t("skipColumn")}</option>
                    {fields.map((f) => (
                      <option key={f} value={f}>
                        {t(`field.${f}`)}
                      </option>
                    ))}
                  </Select>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {step === "preview" && job && (
        <div className="grid gap-4">
          <p className="text-sm">{t("previewBody", { valid: job.valid, total: job.total })}</p>
          {job.row_errors.length > 0 && (
            <div className="grid gap-2">
              <h3 className="text-sm font-medium">{t("problems", { count: job.total - job.valid })}</h3>
              <ul className="grid max-h-64 gap-1 overflow-y-auto rounded-md bg-surface-subtle p-3 text-sm">
                {job.row_errors.map((e, k) => (
                  <li key={k}>
                    <span className="tabular-nums text-muted-foreground">{t("row", { n: e.row })}</span> · {e.field === "row" ? "" : `${t(`field.${e.field}`)}: `}
                    {t.has(`code.${e.code}`) ? t(`code.${e.code}` as "code.invalid") : e.code}
                  </li>
                ))}
              </ul>
              <p className="text-xs text-muted-foreground">{t("problemsBody")}</p>
            </div>
          )}
          <div>
            <Button type="button" variant="ghost" onClick={() => setRemap(true)}>
              {t("changeMapping")}
            </Button>
          </div>
        </div>
      )}

      {step === "busy" && job && (
        <div className="grid gap-3" aria-live="polite">
          <p className="text-sm">
            <ImportLine job={job} />
          </p>
          {status === "importing" && job.total > 0 && (
            <div className="h-2 overflow-hidden rounded-full bg-surface-subtle" role="progressbar" aria-valuemin={0} aria-valuemax={job.total} aria-valuenow={job.processed} aria-label={t("progress")}>
              <div className="h-full rounded-full bg-primary transition-[width] duration-(--duration-base) ease-standard" style={{ width: `${Math.round((100 * job.processed) / job.total)}%` }} />
            </div>
          )}
          <p className="text-xs text-muted-foreground">{t("background")}</p>
        </div>
      )}

      {step === "done" && job && (
        <div className="grid gap-3">
          <dl className="grid grid-cols-3 gap-2 text-center">
            {(["added", "duplicates", "failed"] as const).map((k) => (
              <div key={k} className="rounded-md bg-surface-subtle p-3">
                <dt className="text-xs text-muted-foreground">{t(`summary.${k}`)}</dt>
                <dd className="text-xl font-semibold tabular-nums">{job[k]}</dd>
              </div>
            ))}
          </dl>
          {job.pending_duplicates > 0 && (
            <div className="grid gap-2 rounded-md border p-3 text-sm">
              <p>{t("duplicatesBody", { count: job.pending_duplicates })}</p>
              <div>
                <Button type="button" size="sm" onClick={() => onReviewDuplicates(job)}>
                  {t("reviewDuplicates", { count: job.pending_duplicates })}
                </Button>
              </div>
            </div>
          )}
          {job.has_error_file && (
            <div>
              <Button type="button" variant="ghost" onClick={() => void failedRows()}>
                {t("failedRowsLong")}
              </Button>
            </div>
          )}
        </div>
      )}

      {step === "failed" && job && (
        <p className="text-sm">
          <ImportLine job={job} />
        </p>
      )}
    </FormSheet>
  );
}

