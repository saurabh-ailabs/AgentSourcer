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

type Status = Schemas["SourcesStatus"];

// The public sources sourcing runs search (PRD §9). GitHub works without a token, with its
// free (lower) limits; a workspace token, checked with GitHub and stored encrypted, raises them.
export function SourcesSettings({ status: initial }: { status: Status | null }) {
  const t = useTranslations("sources");
  const locale = useLocale();
  const [status, setStatus] = useState(initial);
  const [token, setToken] = useState("");
  const [error, setError] = useState<string>();
  const [pending, setPending] = useState(false);
  if (!status) return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;
  const gh = status.github;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError(undefined);
    const v = token.trim();
    if (v.length < 20) return setError(t("errors.format"));
    setPending(true);
    const { data, error: err } = await api.PUT("/settings/sources/github", { body: { token: v } });
    setPending(false);
    if (!data) {
      const code = (err as { detail?: unknown } | undefined)?.detail;
      return setError(code === "invalid_token" ? t("errors.invalid_token") : t("errors.generic"));
    }
    setStatus(data);
    setToken("");
    toast.success(t("saved"));
  }

  async function remove() {
    setPending(true);
    const { data } = await api.DELETE("/settings/sources/github");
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
          <p className="font-medium break-words">{gh.has_token ? t("tokenEnding", { last4: gh.last4 ?? "" }) : t("free")}</p>
          <p className="text-muted-foreground">
            {gh.has_token && gh.updated_at ? t("addedBy", { name: gh.updated_by_name ?? "", date: day.format(new Date(gh.updated_at)) }) : t("freeBody")}
          </p>
        </div>
        {gh.has_token && (
          <Button type="button" variant="ghost" size="sm" disabled={pending} onClick={() => void remove()}>
            {t("remove")}
          </Button>
        )}
      </div>
      <form onSubmit={save} noValidate className="grid gap-4">
        <h3 className="text-sm font-semibold">{gh.has_token ? t("change") : t("add")}</h3>
        <Field
          id="github-token"
          label={t("token")}
          type="password"
          autoComplete="off"
          spellCheck={false}
          placeholder="github_pat_…"
          hint={t("tokenHint")}
          value={token}
          onChange={(e) => setToken(e.target.value)}
        />
        {error && (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}
        <Button type="submit" className="justify-self-start" disabled={pending}>
          {t("save")}
        </Button>
      </form>
      <div className="grid gap-1 text-sm">
        <h3 className="font-semibold">{t("otherTitle")}</h3>
        <p className="text-muted-foreground">{t("otherBody")}</p>
      </div>
    </div>
  );
}
