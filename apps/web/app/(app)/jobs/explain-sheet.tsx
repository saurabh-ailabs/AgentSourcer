"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import type { Schemas } from "api-client";
import { FormSheet } from "@/components/form-sheet";
import { api } from "@/lib/api";

// Confirm before the AI reads the job's candidates: it uses credits (PRD §10). Tenant users
// see how many people it reads; only the platform admin sees a cost.
export function ExplainSheet({ jobId, onClose, onQueued }: { jobId: string; onClose: () => void; onQueued: () => void }) {
  const t = useTranslations("candidates.explain");
  const locale = useLocale();
  const [est, setEst] = useState<Schemas["Estimate"] | null>(null);
  const [pending, setPending] = useState(false);
  useEffect(() => {
    void api.GET("/jobs/{job_id}/explain", { params: { path: { job_id: jobId } } }).then(({ data }) => setEst(data ?? null));
  }, [jobId]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setPending(true);
    const { data } = await api.POST("/jobs/{job_id}/explain", { params: { path: { job_id: jobId } }, body: {} });
    setPending(false);
    if (!data) return toast.error(t("error"));
    toast.success(data.queued ? t("queued", { count: data.queued }) : t("upToDate"));
    if (data.queued) onQueued();
    onClose();
  }

  const money = !est?.ai || est.cost_usd == null ? null : new Intl.NumberFormat(locale, { style: "currency", currency: "USD", minimumFractionDigits: 2 }).format(Math.max(est.cost_usd, 0.01));
  return (
    <FormSheet open onOpenChange={(o) => !o && onClose()} title={t("title")} description={t("body")} submitLabel={t("start")} pending={pending} disabled={!est?.ai || !est.requested_count} onSubmit={(e) => void submit(e)}>
      {est && (
        <div className="grid gap-3 text-sm">
          {est.ai ? <p>{t("count", { count: est.requested_count })}</p> : <p className="text-muted-foreground">{t("noAi")}</p>}
          <p className="text-muted-foreground">{t("never")}</p>
          {money && (
            <div className="grid gap-1 rounded-md border bg-surface-subtle p-3">
              <p className="font-medium">{t("costTitle")}</p>
              <p className="text-muted-foreground">{t("cost", { cost: money })}</p>
            </div>
          )}
        </div>
      )}
    </FormSheet>
  );
}
