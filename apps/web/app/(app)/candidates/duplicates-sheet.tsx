"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { ArrowRightIcon } from "lucide-react";
import { cn } from "cn";
import type { Schemas } from "api-client";
import { FormSheet } from "@/components/form-sheet";
import { placeLabel } from "@/components/location-fields";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

type Import = Schemas["ImportJob"];
type Dup = Schemas["ImportDuplicate"];
type Values = Schemas["SheetValues"];
const ROWS = ["full_name", "current_title", "current_company", "location", "experience_years", "email", "phone", "links"] as const;

// Rows that matched someone already in the workspace (the duplicate rules). Approving one
// replaces that person's details with the sheet's (old values stay in their history) and adds
// them to the row's job; skipping leaves them as they are. Both can be undone.
export function DuplicatesSheet({ job, onClose, onChanged }: { job: Import; onClose: () => void; onChanged: () => void }) {
  const t = useTranslations("imports.dupes");
  const c = useTranslations("common");
  const locale = useLocale();
  const [rows, setRows] = useState<Dup[]>();
  const [pending, setPending] = useState(false);
  const path = { params: { path: { import_id: job.id } } };

  const load = async () => {
    const { data } = await api.GET("/imports/{import_id}/duplicates", path);
    if (data) setRows(data);
  };
  useEffect(() => {
    void api.GET("/imports/{import_id}/duplicates", { params: { path: { import_id: job.id } } }).then(({ data }) => data && setRows(data));
  }, [job.id]);

  async function decide(kind: "approve" | "skip", ids: string[]) {
    setPending(true);
    const body = { ids, all: ids.length === 0 };
    const url = kind === "approve" ? "/imports/{import_id}/duplicates/approve" : "/imports/{import_id}/duplicates/skip";
    const { data } = await api.POST(url, { ...path, body });
    setPending(false);
    if (!data) return toast.error(t("failed"));
    const decided = ids.length ? ids : (rows ?? []).filter((r) => r.status === "pending").map((r) => r.id);
    await load();
    onChanged();
    toast.success(t(kind === "approve" ? "approved" : "skipped", { count: data.count }), {
      duration: 10_000,
      action: { label: c("undo"), onClick: () => void undo(decided) },
    });
  }

  async function undo(ids: string[]) {
    const { data } = await api.POST("/imports/{import_id}/duplicates/undo", { ...path, body: { ids, all: false } });
    if (!data) return toast.error(t("failed"));
    await load();
    onChanged();
  }

  const show = (v: Values, k: (typeof ROWS)[number]): string => {
    if (k === "location") return v.location ? placeLabel(v.location, locale) : "";
    if (k === "links") return v.links.join(", ");
    if (k === "experience_years") return v.experience_years == null ? "" : t("years", { n: v.experience_years });
    return v[k] ?? "";
  };
  const waiting = (rows ?? []).filter((r) => r.status === "pending");

  return (
    <FormSheet
      open
      wide
      onOpenChange={(o) => !o && onClose()}
      title={t("title")}
      description={t("body")}
      submitLabel={t("approveAll", { count: waiting.length })}
      pending={pending}
      disabled={waiting.length === 0}
      onSubmit={(e) => {
        e.preventDefault();
        void decide("approve", []);
      }}
    >
      {waiting.length > 1 && (
        <div>
          <Button type="button" variant="ghost" disabled={pending} onClick={() => void decide("skip", [])}>
            {t("skipAll")}
          </Button>
        </div>
      )}
      {rows === undefined ? (
        <p className="text-sm text-muted-foreground">{c("loading")}</p>
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("none")}</p>
      ) : (
        <ul className="grid gap-3">
          {rows.map((r) => (
            <li key={r.id} className="grid gap-3 rounded-lg border p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="font-semibold">{show(r.existing, "full_name") || t("row", { n: r.row })}</span>
                  <span className="rounded-md border border-warning bg-warning-soft px-1.5 py-0.5 text-xs font-medium">{t(`reason.${r.reason}`)}</span>
                </p>
                <p className="text-sm text-muted-foreground">
                  {t("row", { n: r.row })}
                  {r.job_title && <> · {t("intoJob", { title: r.job_title })}</>}
                </p>
              </div>
              <Compare r={r} show={show} />
              <div className="flex flex-wrap items-center justify-end gap-2">
                {r.status === "pending" ? (
                  <>
                    <Button type="button" size="sm" variant="ghost" disabled={pending} onClick={() => void decide("skip", [r.id])}>
                      {t("skip")}
                    </Button>
                    <Button type="button" size="sm" disabled={pending} onClick={() => void decide("approve", [r.id])}>
                      {t("approve")}
                    </Button>
                  </>
                ) : (
                  <>
                    <p className="text-sm text-muted-foreground">{t(`decided.${r.status}`)}</p>
                    <Button type="button" size="sm" variant="ghost" disabled={pending} onClick={() => void undo([r.id])}>
                      {c("undo")}
                    </Button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </FormSheet>
  );
}

// The record now and the sheet's row, field by field. Fields that will change stand out
// (icon + "will change", not colour alone); fields that stay the same are quiet.
function Compare({ r, show }: { r: Dup; show: (v: Values, k: (typeof ROWS)[number]) => string }) {
  const t = useTranslations("imports.dupes");
  const f = useTranslations("imports.field");
  const rows = ROWS.map((k) => {
    const now = show(r.existing, k);
    const next = show(r.sheet, k);
    return { k, now, next, changes: next !== "" && next !== now && r.status !== "skipped" };
  }).filter((x) => x.now || x.next);
  const changing = rows.filter((x) => x.changes).length;
  return (
    <div className="grid gap-2">
      <p className="text-sm font-medium">{r.status === "pending" ? t("changeCount", { count: changing }) : null}</p>
      <dl className="grid rounded-md border text-sm">
        <div className="hidden grid-cols-[8rem_minmax(0,1fr)_minmax(0,1fr)] gap-3 border-b bg-surface-subtle px-3 py-2 text-xs font-medium text-muted-foreground sm:grid">
          <span>{t("fieldCol")}</span>
          <span>{t("now")}</span>
          <span>{t("sheet")}</span>
        </div>
        {rows.map(({ k, now, next, changes }) => (
          <div key={k} className={cn("grid gap-1 border-b px-3 py-2.5 last:border-b-0 sm:grid-cols-[8rem_minmax(0,1fr)_minmax(0,1fr)] sm:gap-3", changes && "bg-warning-soft")}>
            <dt className="text-sm text-muted-foreground">{k === "links" ? t("links") : f(k)}</dt>
            <dd className={cn("break-words", changes ? "text-muted-foreground" : "text-foreground")}>
              <span className="me-1 text-xs text-muted-foreground sm:hidden">{t("now")}:</span>
              {now || <span className="text-subtle-foreground">{t("empty")}</span>}
            </dd>
            <dd className="break-words">
              <span className="me-1 text-xs text-muted-foreground sm:hidden">{t("sheet")}:</span>
              {changes ? (
                <span className="inline-flex flex-wrap items-center gap-1.5 font-medium">
                  <ArrowRightIcon className="size-3.5 shrink-0 text-warning" aria-hidden />
                  {next}
                  <span className="text-xs font-normal text-muted-foreground">{t(r.status === "approved" ? "updated" : "willUpdate")}</span>
                </span>
              ) : (
                <span className="text-muted-foreground">{next ? t("same") : t("empty")}</span>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
