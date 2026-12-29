"use client";

import { useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { KeyRoundIcon, LockIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { Field } from "@/components/form";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

type Status = Schemas["KeyStatus"];

// Which AI key this workspace uses (PRD §10): its own Anthropic key, or the platform's. The key
// is checked with the provider before it is saved, stored encrypted, and never shown again.
export function AiSettings({ status: initial }: { status: Status | null }) {
  const t = useTranslations("ai");
  const locale = useLocale();
  const [status, setStatus] = useState(initial);
  const [key, setKey] = useState("");
  const [error, setError] = useState<string>();
  const [pending, setPending] = useState(false);
  if (!status) return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError(undefined);
    if (!/^sk-ant-[A-Za-z0-9_-]{14,}$/.test(key.trim())) return setError(t("errors.format"));
    setPending(true);
    const { data, response } = await api.PUT("/settings/ai/key", { body: { api_key: key.trim() } });
    setPending(false);
    if (!data) return setError(t(response.status === 409 ? "errors.invalid" : "errors.generic"));
    setStatus(data);
    setKey("");
    toast.success(t("saved"));
  }

  async function remove() {
    setPending(true);
    const { data } = await api.DELETE("/settings/ai/key");
    setPending(false);
    if (!data) return toast.error(t("errors.generic"));
    setStatus(data);
    toast.success(t("removed"));
  }

  const day = new Intl.DateTimeFormat(locale, { dateStyle: "medium" });
  return (
    <div className="grid max-w-lg gap-6">
      <div>
        <h2 className="text-base font-semibold">{t("title")}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("body")}</p>
      </div>
      <div className="flex items-start gap-3 rounded-lg border bg-surface p-4">
        <KeyRoundIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
        <div className="grid min-w-0 flex-1 gap-1 text-sm">
          <p className="font-medium">{status.own_key ? t("own", { last4: status.last4 ?? "" }) : status.platform_key ? t("platform") : t("none")}</p>
          <p className="text-muted-foreground">
            {status.own_key && status.updated_at ? t("ownSince", { date: day.format(new Date(status.updated_at)) }) : status.platform_key ? t("platformBody") : t("noneBody")}
          </p>
        </div>
        {status.own_key && (
          <Button type="button" variant="ghost" size="sm" disabled={pending} onClick={() => void remove()}>
            {t("remove")}
          </Button>
        )}
      </div>
      <form onSubmit={save} noValidate className="grid gap-4">
        <Field
          id="ai-key"
          label={status.own_key ? t("replace") : t("add")}
          type="password"
          autoComplete="off"
          spellCheck={false}
          placeholder="sk-ant-…"
          hint={t("hint")}
          value={key}
          onChange={(e) => setKey(e.target.value)}
          error={error}
        />
        <Button type="submit" className="justify-self-start" disabled={pending || !key.trim()}>
          {t("save")}
        </Button>
      </form>
    </div>
  );
}
