"use client";

import { useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { BanIcon, LockIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { Field } from "@/components/form";
import { FormSheet } from "@/components/form-sheet";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";

type Privacy = Schemas["Privacy"];
type Block = Privacy["blocks"][number];
type Kind = Block["kind"];
const KINDS: Kind[] = ["email", "phone", "url"];

// Data requests (PRD §9.5): the block list that stops deleted people being added again, and
// the log of exports and deletes. Values are kept only as a keyed hash, so a block can't show
// whose it is; unblocking can't be undone for the same reason, so it asks first.
export function PrivacySettings({ initial, timezone }: { initial: Privacy | null; timezone: string }) {
  const t = useTranslations("privacy");
  const locale = useLocale();
  const [data, setData] = useState(initial);
  const [kind, setKind] = useState<Kind>("email");
  const [value, setValue] = useState("");
  const [error, setError] = useState<string>();
  const [pending, setPending] = useState(false);
  const [unblocking, setUnblocking] = useState<Block | null>(null);
  if (!data) return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;
  const day = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: timezone });

  async function reload() {
    const { data: fresh } = await api.GET("/settings/privacy");
    if (fresh) setData(fresh);
  }

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setError(undefined);
    if (value.trim().length < 3) return setError(t("errors.invalid"));
    setPending(true);
    const { response } = await api.POST("/settings/privacy/blocks", { body: { kind, value: value.trim() } });
    setPending(false);
    if (!response.ok) return setError(response.status === 422 ? t("errors.invalid") : t("errors.generic"));
    setValue("");
    toast.success(t("added"));
    await reload();
  }

  async function unblock(e: React.FormEvent) {
    e.preventDefault();
    if (!unblocking) return;
    setPending(true);
    const { response } = await api.DELETE("/settings/privacy/blocks/{block_id}", { params: { path: { block_id: unblocking.id } } });
    setPending(false);
    setUnblocking(null);
    if (!response.ok) return toast.error(t("errors.generic"));
    toast.success(t("removed"));
    await reload();
  }

  return (
    <div className="grid max-w-2xl gap-8">
      <div>
        <h2 className="text-base font-semibold">{t("title")}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("body")}</p>
      </div>

      <section aria-labelledby="blocks-title" className="grid gap-4">
        <div>
          <h3 id="blocks-title" className="text-sm font-semibold">
            {t("blocksTitle")}
          </h3>
          <p className="mt-1 text-sm text-muted-foreground">{t("blocksBody")}</p>
        </div>
        <form onSubmit={add} noValidate className="grid gap-3 sm:grid-cols-[10rem_minmax(0,1fr)_auto] sm:items-start">
          <div className="grid gap-1.5">
            <Label htmlFor="block-kind">{t("kindLabel")}</Label>
            <Select id="block-kind" value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
              {KINDS.map((k) => (
                <option key={k} value={k}>
                  {t(`kind.${k}`)}
                </option>
              ))}
            </Select>
          </div>
          <Field id="block-value" label={t("valueLabel")} autoComplete="off" placeholder={t(`valuePlaceholder.${kind}`)} value={value} error={error} onChange={(e) => setValue(e.target.value)} />
          <Button type="submit" variant="secondary" className="sm:mt-5" disabled={pending}>
            {t("add")}
          </Button>
        </form>
        {data.blocks.length ? (
          <ul className="divide-y rounded-lg border bg-surface">
            {data.blocks.map((b) => (
              <li key={b.id} className="flex items-center gap-3 px-4 py-2.5">
                <BanIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                <div className="grid min-w-0 flex-1 gap-0.5 text-sm">
                  <p className="font-medium">
                    {t(`kind.${b.kind}`)} · {t(`reason.${b.reason}`)}
                    {b.platform && <span className="text-muted-foreground"> · {t("platform")}</span>}
                  </p>
                  <p className="text-xs text-muted-foreground">{b.created_by_name ? t("byOn", { name: b.created_by_name, date: day.format(new Date(b.created_at)) }) : day.format(new Date(b.created_at))}</p>
                </div>
                {!b.platform && (
                  <Button type="button" variant="ghost" size="sm" onClick={() => setUnblocking(b)}>
                    {t("remove")}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">{t("noBlocks")}</p>
        )}
      </section>

      <section aria-labelledby="requests-title" className="grid gap-4">
        <div>
          <h3 id="requests-title" className="text-sm font-semibold">
            {t("requestsTitle")}
          </h3>
          <p className="mt-1 text-sm text-muted-foreground">{t("requestsBody")}</p>
        </div>
        {data.requests.length ? (
          <ul className="divide-y rounded-lg border bg-surface">
            {data.requests.map((r) => (
              <li key={r.id} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 px-4 py-2.5 text-sm">
                <span className="font-medium">
                  {t(`type.${r.type}`)} · {t(`status.${r.status as "completed"}`)}
                </span>
                <span className="text-xs text-muted-foreground">{t("byOn", { name: r.handled_by_name ?? "", date: day.format(new Date(r.completed_at ?? r.received_at)) })}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">{t("noRequests")}</p>
        )}
      </section>

      <FormSheet open={unblocking !== null} onOpenChange={(o) => !o && setUnblocking(null)} title={t("unblockTitle")} description={t("unblockBody")} submitLabel={t("remove")} pending={pending} destructive onSubmit={unblock}>
        <p className="text-sm">{unblocking && `${t(`kind.${unblocking.kind}`)} · ${t(`reason.${unblocking.reason}`)}`}</p>
      </FormSheet>
    </div>
  );
}
