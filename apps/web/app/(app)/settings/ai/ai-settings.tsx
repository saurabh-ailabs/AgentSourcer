"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { CircleAlertIcon, CopyIcon, EyeIcon, EyeOffIcon, KeyRoundIcon, LockIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { Field } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";

type Status = Schemas["KeyStatus"];
type Provider = Schemas["KeyIn"]["provider"] & string;
const PROVIDERS: Provider[] = ["anthropic", "openai", "deepseek", "openai_compatible"];
const MODEL_HINT: Record<Provider, string> = { anthropic: "", openai: "gpt-5-mini", deepseek: "deepseek-chat", openai_compatible: "llama3.1" };

// Which AI provider this workspace uses (PRD §10): Anthropic by default (the platform's key, or
// the workspace's own), or its own OpenAI, DeepSeek or OpenAI-compatible server (Ollama and
// the like). The key is checked with the provider before it is saved and stored encrypted; an
// admin can show it again (audited) to check which key is in place before replacing it.
export function AiSettings({ status: initial }: { status: Status | null }) {
  const t = useTranslations("ai");
  const locale = useLocale();
  const [status, setStatus] = useState(initial);
  const [provider, setProvider] = useState<Provider>(initial?.own_key ? initial.provider : "anthropic");
  const [key, setKey] = useState("");
  const [model, setModel] = useState(initial?.model ?? "");
  const [baseUrl, setBaseUrl] = useState(initial?.base_url ?? "");
  const [error, setError] = useState<string>();
  const [pending, setPending] = useState(false);
  const [shown, setShown] = useState<string>();
  useEffect(() => {
    if (!shown) return;
    const id = setTimeout(() => setShown(undefined), 60_000);
    return () => clearTimeout(id);
  }, [shown]);
  if (!status) return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;

  const name = (p: Provider) => t(`provider.${p}`);
  const short = (p: Provider) => t(`providerShort.${p}`);
  // The saved key of the same provider is kept when the key field is left empty.
  const keepsKey = status.own_key && status.provider === provider && status.has_key;
  const keyOptional = keepsKey || provider === "openai_compatible";

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError(undefined);
    const k = key.trim();
    if (!k && !keyOptional) return setError(t("errors.keyRequired"));
    if (k && provider === "anthropic" && !/^sk-ant-[A-Za-z0-9_-]{14,}$/.test(k)) return setError(t("errors.format"));
    if (provider !== "anthropic" && !model.trim()) return setError(t("errors.modelRequired"));
    if (provider === "openai_compatible" && !/^https?:\/\/\S+$/.test(baseUrl.trim())) return setError(t("errors.baseUrl"));
    setPending(true);
    const { data, error: err } = await api.PUT("/settings/ai/key", {
      body: {
        provider,
        api_key: k || null,
        model: provider === "anthropic" ? null : model.trim(),
        base_url: provider === "openai_compatible" ? baseUrl.trim() : null,
      },
    });
    setPending(false);
    if (!data) {
      const code = (err as { detail?: unknown } | undefined)?.detail;
      const known = ["invalid_key", "private_url", "key_required"];
      return setError(typeof code === "string" && known.includes(code) ? t(`errors.${code}`, { provider: short(provider) }) : t("errors.generic"));
    }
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
    setProvider("anthropic");
    setModel("");
    setBaseUrl("");
    toast.success(t(data.platform_key ? "removed" : "removedNone"));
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
  const current = status.own_key
    ? [status.provider === "openai_compatible" ? t("ownServer") : name(status.provider), status.model, status.base_url, status.has_key ? t("keyEnding", { last4: status.last4 ?? "" }) : t("noKey")].filter(Boolean).join(" · ")
    : status.platform_key
      ? t("platform")
      : t("none");
  return (
    <div className="grid max-w-lg gap-6">
      <div>
        <h2 className="text-base font-semibold">{t("title")}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("body")}</p>
      </div>
      <div className="flex items-start gap-3 rounded-lg border bg-surface p-4">
        <KeyRoundIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
        <div className="grid min-w-0 flex-1 gap-1 text-sm">
          <p className="font-medium break-words">{current}</p>
          <p className="text-muted-foreground">
            {status.own_key && status.updated_at
              ? t("ownSince", { name: status.updated_by_name ?? "", date: day.format(new Date(status.updated_at)) })
              : status.platform_key
                ? t("platformBody")
                : t("noneBody")}
          </p>
        </div>
        {status.own_key && (
          <div className="flex shrink-0 flex-wrap justify-end gap-1">
            {status.has_key && (
              <Button type="button" variant="ghost" size="sm" disabled={pending} aria-pressed={!!shown} onClick={() => (shown ? setShown(undefined) : void reveal())}>
                {shown ? <EyeOffIcon aria-hidden /> : <EyeIcon aria-hidden />}
                {shown ? t("hide") : t("show")}
              </Button>
            )}
            <Button type="button" variant="ghost" size="sm" disabled={pending} onClick={() => void remove()}>
              {t("remove")}
            </Button>
          </div>
        )}
      </div>
      {shown && (
        <div className="grid gap-2 rounded-lg border p-4">
          <p className="text-sm font-medium" id="ai-key-shown">
            {t("shownLabel")}
          </p>
          <div className="flex items-center gap-2">
            <code aria-labelledby="ai-key-shown" className="min-w-0 flex-1 break-all rounded-md bg-muted px-3 py-2 font-mono text-sm">
              {shown}
            </code>
            <Button type="button" variant="secondary" size="sm" onClick={() => void copy()}>
              <CopyIcon aria-hidden />
              {t("copy")}
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">{t("shownNote")}</p>
        </div>
      )}
      <form onSubmit={save} noValidate className="grid gap-4">
        <h3 className="text-sm font-semibold">{status.own_key ? t("change") : t("useOwn")}</h3>
        <div className="grid gap-1.5">
          <Label htmlFor="ai-provider">{t("providerLabel")}</Label>
          <Select
            id="ai-provider"
            value={provider}
            onChange={(e) => {
              const p = e.target.value as Provider;
              setProvider(p);
              setError(undefined);
              setModel(status.own_key && status.provider === p ? (status.model ?? "") : "");
            }}
          >
            {PROVIDERS.map((p) => (
              <option key={p} value={p}>
                {name(p)}
                {p === "anthropic" ? ` (${t("default")})` : ""}
              </option>
            ))}
          </Select>
        </div>
        {provider === "openai_compatible" && (
          <Field
            id="ai-base-url"
            label={t("baseUrl")}
            type="url"
            inputMode="url"
            autoComplete="off"
            spellCheck={false}
            placeholder="https://ollama.example.com/v1"
            hint={t("baseUrlHint")}
            value={baseUrl}
            onChange={(e) => setBaseUrl(e.target.value)}
          />
        )}
        <Field
          id="ai-key"
          label={keyOptional ? t("keyOptional") : t("key")}
          type="password"
          autoComplete="off"
          spellCheck={false}
          placeholder={provider === "anthropic" ? "sk-ant-…" : ""}
          hint={keepsKey ? t("keepHint") : t(`hint.${provider}`)}
          value={key}
          onChange={(e) => setKey(e.target.value)}
        />
        {provider !== "anthropic" && (
          <Field
            id="ai-model"
            label={t("model")}
            autoComplete="off"
            spellCheck={false}
            placeholder={MODEL_HINT[provider]}
            hint={t("modelHint")}
            value={model}
            onChange={(e) => setModel(e.target.value)}
          />
        )}
        {provider !== "anthropic" && (
          <p className="flex gap-2 rounded-md bg-muted p-3 text-sm text-muted-foreground">
            <CircleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
            {t("untested")}
          </p>
        )}
        {error && (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}
        <Button type="submit" className="justify-self-start" disabled={pending}>
          {t("save")}
        </Button>
      </form>
    </div>
  );
}
