"use client";

import { type Ref, useCallback, useEffect, useImperativeHandle, useState } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { CircleAlertIcon, CircleCheckIcon, CircleXIcon, DownloadIcon, FileSpreadsheetIcon, Loader2Icon } from "lucide-react";
import type { Schemas } from "api-client";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { ActionLine } from "../jobs/resume-uploads";
import { DuplicatesSheet } from "./duplicates-sheet";
import { ImportSheet, type ImportTarget } from "./import-sheet";

type Import = Schemas["ImportJob"];
const BUSY = new Set(["uploading", "reading", "validating", "importing"]);

const HIDDEN = "hidden-imports";
const hiddenIds = (): string[] => JSON.parse(localStorage.getItem(HIDDEN) ?? "[]");

// Excel / CSV import into a job, an event or the Talent Bank (PRD §6.4): a start button,
// the template, and this target's imports of the last 30 days with what each still needs.
// compact: no box or button (the parent starts imports through ref); only imports that still
// need something show, as slim lines a person can hide.
export function ImportPanel({ target, onAdded, compact, ref }: { target: ImportTarget; onAdded: () => void; compact?: boolean; ref?: Ref<{ start: () => void }> }) {
  const t = useTranslations("imports");
  const c = useTranslations("common");
  const [imports, setImports] = useState<Import[]>([]);
  const [open, setOpen] = useState<Import | "new">();
  const [dupes, setDupes] = useState<Import>();
  // shortcut: hidden lines live in this browser only, move to the server if people ask for it across devices.
  const [hidden, setHidden] = useState<string[]>([]);
  useImperativeHandle(ref, () => ({ start: () => setOpen("new") }));
  const jobId = target.kind === "job" ? target.jobId : undefined;
  const eventId = target.kind === "event" ? target.eventId : undefined;

  const load = useCallback(() => api.GET("/imports", { params: { query: { job_id: jobId, event_id: eventId } } }).then(({ data }) => data && setImports(data)), [jobId, eventId]);
  useEffect(() => {
    void api.GET("/imports", { params: { query: { job_id: jobId, event_id: eventId } } }).then(({ data }) => {
      setHidden(hiddenIds());
      if (data) setImports(data);
    });
  }, [jobId, eventId]);

  const merge = (i: Import) => setImports((all) => (all.some((x) => x.id === i.id) ? all.map((x) => (x.id === i.id ? i : x)) : [i, ...all]));

  async function failedRows(i: Import) {
    const { data } = await api.GET("/imports/{import_id}/failed-rows", { params: { path: { import_id: i.id } } });
    if (!data) return toast.error(t("errors.generic"));
    window.location.assign(data.url);
  }

  const sheets = (
    <>
      {open && (
        <ImportSheet
          target={target}
          initial={open === "new" ? undefined : open}
          onChange={(i) => {
            merge(i);
            if (i.status === "done") onAdded();
          }}
          onClose={() => setOpen(undefined)}
          onReviewDuplicates={(i) => {
            setOpen(undefined);
            setDupes(i);
          }}
        />
      )}
      {dupes && (
        <DuplicatesSheet
          job={dupes}
          onClose={() => {
            setDupes(undefined);
            void load();
          }}
          onChanged={onAdded}
        />
      )}
    </>
  );

  const actions = (i: Import) => (
      <span className="flex flex-wrap gap-1">
        {(i.status === "mapping" || i.status === "ready" || BUSY.has(i.status)) && (
          <Button type="button" size="sm" variant={BUSY.has(i.status) ? "ghost" : "primary"} onClick={() => setOpen(i)}>
            {t(BUSY.has(i.status) ? "show" : "continue")}
          </Button>
        )}
        {i.pending_duplicates > 0 && (
          <Button type="button" size="sm" onClick={() => setDupes(i)}>
            {t("reviewDuplicates", { count: i.pending_duplicates })}
          </Button>
        )}
        {i.has_error_file && (
          <Button type="button" size="sm" variant="ghost" onClick={() => void failedRows(i)}>
            <DownloadIcon aria-hidden />
            {t("failedRows")}
          </Button>
        )}
      </span>
  );

  if (compact) {
    const needs = (i: Import) => i.status !== "done" || i.pending_duplicates > 0 || i.has_error_file;
    const shown = imports.filter((i) => needs(i) && !hidden.includes(i.id));
    const keep = (ids: string[]) => {
      localStorage.setItem(HIDDEN, JSON.stringify(ids));
      setHidden(ids);
    };
    const hide = (i: Import) => {
      keep([...hiddenIds(), i.id].slice(-200));
      toast.success(t("hidden", { file: i.filename }), {
        duration: 10_000,
        action: { label: c("undo"), onClick: () => keep(hiddenIds().filter((x) => x !== i.id)) },
      });
    };
    return (
      <>
        {shown.length > 0 && (
          <ul className="grid gap-1" aria-label={t("label")} aria-live="polite">
            {shown.map((i) => (
              <ActionLine
                key={i.id}
                icon={<StatusIcon job={i} />}
                name={i.filename}
                note={<ImportLine job={i} />}
                onDismiss={BUSY.has(i.status) ? undefined : () => hide(i)}
                dismissLabel={t("hide", { file: i.filename })}
              >
                {actions(i)}
              </ActionLine>
            ))}
          </ul>
        )}
        {sheets}
      </>
    );
  }

  return (
    <section aria-label={t("label")} className="grid gap-3 rounded-lg border bg-surface p-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="flex min-w-0 items-center gap-2 text-sm text-muted-foreground">
          <FileSpreadsheetIcon className="size-4 shrink-0" aria-hidden />
          <span>
            {t("lead")}{" "}
            <a href="/api/imports/template" download className="font-medium text-foreground underline-offset-4 hover:underline">
              {t("template")}
            </a>
          </span>
        </p>
        <Button type="button" variant="secondary" onClick={() => setOpen("new")}>
          {t("start")}
        </Button>
      </div>
      {imports.length > 0 && (
        <ul className="grid gap-1" aria-live="polite">
          {imports.map((i) => (
            <li key={i.id} className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-surface-subtle px-3 py-2">
              <span className="flex min-w-0 items-center gap-2 text-sm">
                <StatusIcon job={i} />
                <span className="min-w-0">
                  <span className="block font-medium break-all">{i.filename}</span>
                  <span className="block text-sm text-muted-foreground">
                    <ImportLine job={i} />
                  </span>
                </span>
              </span>
              {actions(i)}
            </li>
          ))}
        </ul>
      )}
      {sheets}
    </section>
  );
}

export function ImportLine({ job: i }: { job: Import }) {
  const t = useTranslations("imports");
  if (i.status === "failed") return <>{t.has(`errors.${i.error}`) ? t(`errors.${i.error}` as "errors.generic") : t("errors.generic")}</>;
  if (i.status === "importing") return <>{t("status.importingCount", { done: i.processed, total: i.total })}</>;
  if (i.status === "done")
    return (
      <>
        {[t("result.added", { count: i.added }), i.duplicates > 0 && t("result.duplicates", { count: i.duplicates }), i.failed > 0 && t("result.failed", { count: i.failed })]
          .filter(Boolean)
          .join(" · ")}
      </>
    );
  return <>{t(`status.${i.status}`)}</>;
}

function StatusIcon({ job }: { job: Import }) {
  if (job.status === "failed") return <CircleXIcon className="size-4 shrink-0 text-danger" aria-hidden />;
  if (job.status === "done" && job.pending_duplicates === 0) return <CircleCheckIcon className="size-4 shrink-0 text-success" aria-hidden />;
  if (BUSY.has(job.status)) return <Loader2Icon className="size-4 shrink-0 animate-spin text-muted-foreground motion-reduce:animate-none" aria-hidden />;
  return <CircleAlertIcon className="size-4 shrink-0 text-warning" aria-hidden />;
}
