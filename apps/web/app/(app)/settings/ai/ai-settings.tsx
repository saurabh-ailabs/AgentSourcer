"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { CopyIcon, EyeIcon, EyeOffIcon, KeyRoundIcon, LockIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { Field } from "@/components/form";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

type Status = Schemas["KeyStatus"];

// Which AI key this workspace uses (PRD §10): its own Anthropic key, or the platform's. The key
// is checked with the provider before it is saved and stored encrypted; an admin can show it
// again (audited) to check which key is in place before replacing it.
export function AiSettings({ status: initial }: { status: Status | null }) {
  const t = useTranslations("ai");
  const locale = useLocale();
  const [status, setStatus] = useState(initial);
  const [key, setKey] = useState("");
  const [error, setError] = useState<string>();
  const [pending, setPending] = useState(false);
  const [shown, setShown] = useState<string>();
  useEffect(() => {
    if (!shown) return;
    const id = setTimeout(() => setShown(undefined), 60_000);
    return () => clearTimeout(id);
  }, [shown]);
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
    setShown(undefined);
    setKey("");
    toast.success(t("saved"));
  }

  async function remove() {
    setPending(true);
    const { data } = await api.DELETE("/settings/ai/key");
    setPending(false);
    if (!data) return toast.error(t("errors.generic"));
    setStatus(data);
    setShown(undefined);
    toast.success(t("removed"));
  }

  async function reveal() {
    setPending(true);
    const { data } = await api.POST("/settings/ai/key/reveal");
    setPending(false);
    if (!data) return toast.error(t("errors.generic"));
    setShown(data.api_key);
  }

  async function copy() {
    if (!shown) return;
    await navigator.clipboard.writeText(shown);
    toast.success(t("copied"));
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
            {status.own_key && status.updated_at ? t("ownSince", { name: status.updated_by_name ?? "", date: day.format(new Date(status.updated_at)) }) : status.platform_key ? t("platformBody") : t("noneBody")}
          </p>
        </div>
        {status.own_key && (
          <div className="flex shrink-0 flex-wrap justify-end gap-1">
            <Button type="button" variant="ghost" size="sm" disabled={pending} aria-pressed={!!shown} onClick={() => (shown ? setShown(undefined) : void reveal())}>
              {shown ? <EyeOffIcon aria-hidden /> : <EyeIcon aria-hidden />}
              {shown ? t("hide") : t("show")}
            </Button>
            <Button type="button" variant="ghost" size="sm" disabled={pending} onClick={() => void remove()}>
              {t("remove")}
            </Button>
          </div>
        )}
      </div>
      {shown && (
        <div className="grid gap-2 rounded-lg border p-4">
          <p className="text-sm font-medium" id="ai-key-shown">{t("shownLabel")}</p>
          <div className="flex items-center gap-2">
            <code aria-labelledby="ai-key-shown" className="min-w-0 flex-1 break-all rounded-md bg-muted px-3 py-2 font-mono text-sm">{shown}</code>
            <Button type="button" variant="secondary" size="sm" onClick={() => void copy()}>
              <CopyIcon aria-hidden />
              {t("copy")}
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">{t("shownNote")}</p>
        </div>
      )}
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
