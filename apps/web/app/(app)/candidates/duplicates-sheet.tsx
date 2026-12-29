"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { ArrowRightIcon } from "lucide-react";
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
  const f = useTranslations("imports.field");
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
            <li key={r.id} className="grid gap-3 rounded-lg border p-3">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="text-sm font-medium">
                  {t("row", { n: r.row })} · {t(`reason.${r.reason}`)}
                </p>
                {r.job_title && <p className="text-xs text-muted-foreground">{t("intoJob", { title: r.job_title })}</p>}
              </div>
              <table className="w-full table-fixed text-sm">
                <caption className="sr-only">{t("compare", { n: r.row })}</caption>
                <thead>
                  <tr className="text-start text-xs text-muted-foreground">
                    <th scope="col" className="w-1/4 pb-1 text-start font-normal">
                      <span className="sr-only">{t("fieldCol")}</span>
                    </th>
                    <th scope="col" className="pb-1 text-start font-normal">
                      {t("now")}
                    </th>
                    <th scope="col" className="pb-1 text-start font-normal">
                      {t("sheet")}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {ROWS.map((k) => {
                    const now = show(r.existing, k);
                    const next = show(r.sheet, k);
                    const changes = next !== "" && next !== now && r.status !== "skipped";
                    if (!now && !next) return null;
                    return (
                      <tr key={k} className="align-top">
                        <th scope="row" className="py-1 pe-2 text-start text-xs font-normal text-muted-foreground">
                          {k === "links" ? t("links") : f(k)}
                        </th>
                        <td className="py-1 pe-2 break-words">{now || "—"}</td>
                        <td className="py-1 break-words">
                          {changes ? (
                            <span className="inline-flex flex-wrap items-baseline gap-1 font-medium">
                              <ArrowRightIcon className="size-3 shrink-0 self-center" aria-hidden />
                              {next}
                              <span className="text-xs font-normal text-muted-foreground">{t(r.status === "approved" ? "updated" : "willUpdate")}</span>
                            </span>
                          ) : (
                            <span className="text-muted-foreground">{next || "—"}</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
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
