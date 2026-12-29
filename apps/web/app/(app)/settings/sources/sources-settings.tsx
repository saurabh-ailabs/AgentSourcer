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
type Key = keyof Status;

// The public sources sourcing runs search (PRD §9). GitHub works without a token, with its
// free (lower) limits; X-ray (Brave Search API) runs only with a key. Keys are checked with
// the provider and stored encrypted; only the last 4 characters come back.
export function SourcesSettings({ status: initial }: { status: Status | null }) {
  const t = useTranslations("sources");
  const [status, setStatus] = useState(initial);
  if (!status) return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;
  return (
    <div className="grid max-w-lg gap-8">
      <div>
        <h2 className="text-base font-semibold">{t("title")}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("body")}</p>
      </div>
      <KeyCard source="github" status={status.github} onChange={setStatus} />
      <KeyCard source="xray" status={status.xray} onChange={setStatus} />
      <div className="grid gap-1 text-sm">
        <h3 className="font-semibold">{t("otherTitle")}</h3>
        <p className="text-muted-foreground">{t("otherBody")}</p>
      </div>
    </div>
  );
}

function KeyCard({ source, status, onChange }: { source: Key; status: Status[Key]; onChange: (s: Status) => void }) {
  const t = useTranslations("sources");
  const locale = useLocale();
  const [token, setToken] = useState("");
  const [error, setError] = useState<string>();
  const [pending, setPending] = useState(false);
  const k = (key: string) => t(`${source}.${key}`);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError(undefined);
    const v = token.trim();
    if (v.length < 20) return setError(k("errorFormat"));
    setPending(true);
    const { data, error: err } = await api.PUT("/settings/sources/{key}", { params: { path: { key: source } }, body: { token: v } });
    setPending(false);
    if (!data) {
      const code = (err as { detail?: unknown } | undefined)?.detail;
      return setError(code === "invalid_token" ? k("errorInvalid") : t("errors.generic"));
    }
    onChange(data);
    setToken("");
    toast.success(k("saved"));
  }

  async function remove() {
    setPending(true);
    const { data } = await api.DELETE("/settings/sources/{key}", { params: { path: { key: source } } });
    setPending(false);
    if (!data) return toast.error(t("errors.generic"));
    onChange(data);
    toast.success(k("removed"));
  }

  const day = new Intl.DateTimeFormat(locale, { dateStyle: "medium" });
  return (
    <section aria-labelledby={`${source}-title`} className="grid gap-4">
      <h3 id={`${source}-title`} className="text-sm font-semibold">
        {k("title")}
      </h3>
      <div className="flex items-start gap-3 rounded-lg border bg-surface p-4">
        <KeyRoundIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
        <div className="grid min-w-0 flex-1 gap-1 text-sm">
          <p className="font-medium break-words">{status.has_token ? t("keyEnding", { last4: status.last4 ?? "" }) : k("none")}</p>
          <p className="text-muted-foreground">
            {status.has_token && status.updated_at ? t("addedBy", { name: status.updated_by_name ?? "", date: day.format(new Date(status.updated_at)) }) : k("noneBody")}
          </p>
        </div>
        {status.has_token && (
          <Button type="button" variant="ghost" size="sm" disabled={pending} onClick={() => void remove()}>
            {t("remove")}
          </Button>
        )}
      </div>
      <form onSubmit={save} noValidate className="grid gap-4">
        <Field
          id={`${source}-token`}
          label={status.has_token ? k("replaceLabel") : k("label")}
          type="password"
          autoComplete="off"
          spellCheck={false}
          placeholder={k("placeholder")}
          hint={k("hint")}
          value={token}
          onChange={(e) => setToken(e.target.value)}
        />
        {error && (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}
        <Button type="submit" className="justify-self-start" disabled={pending}>
          {k("save")}
        </Button>
      </form>
    </section>
  );
}
