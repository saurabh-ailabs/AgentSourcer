"use client";

import { useState, useSyncExternalStore } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { CopyIcon, ExternalLinkIcon, LockIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { Field } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";

type Settings = Schemas["CareersSettings"];

// The workspace's public careers page (PRD §6.7): on or off, the privacy notice the consent box
// links to, the AI notice applicants read (§7.8), and the code to show it on the workspace's site.
export function CareersSettings({ initial }: { initial: Settings | null }) {
  const t = useTranslations("careersSettings");
  const [saved, setSaved] = useState(initial);
  const [published, setPublished] = useState(initial?.published ?? false);
  const [notice, setNotice] = useState(initial?.privacy_notice_url ?? "");
  const [aiText, setAiText] = useState(initial?.ai_notice_text ?? "");
  const [error, setError] = useState<string>();
  const [pending, setPending] = useState(false);
  // The site's own address, known only in the browser (empty during the server render).
  const origin = useSyncExternalStore(
    () => () => {},
    () => window.location.origin,
    () => "",
  );
  if (!saved) return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;

  const url = `${origin}${saved.path}`;
  const embed = `<iframe src="${url}?embed=1" title="${t("embedTitle")}" style="width:100%;min-height:640px;border:0"></iframe>`;
  const dirty = published !== saved.published || notice.trim() !== (saved.privacy_notice_url ?? "") || aiText.trim() !== (saved.ai_notice_text ?? "");

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError(undefined);
    if (published && !/^https?:\/\/\S+$/.test(notice.trim())) return setError(t("noticeRequired"));
    setPending(true);
    const { data } = await api.PUT("/settings/careers", { body: { published, privacy_notice_url: notice.trim() || null, ai_notice_text: aiText.trim() || null } });
    setPending(false);
    if (!data) return toast.error(t("failed"));
    setSaved(data);
    toast.success(data.published ? t("savedOn") : t("savedOff"));
  }

  async function copy(text: string) {
    await navigator.clipboard.writeText(text);
    toast.success(t("copied"));
  }

  const textarea = "w-full rounded-md border border-input bg-surface px-3 py-2 text-sm outline-none placeholder:text-subtle-foreground focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-primary/15 pointer-coarse:text-base";
  return (
    <div className="grid max-w-2xl gap-8">
      <div>
        <h2 className="text-base font-semibold">{t("title")}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("body")}</p>
      </div>

      <form onSubmit={save} noValidate className="grid gap-4">
        <label className="flex min-h-11 items-start gap-3 text-sm">
          <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-primary" checked={published} onChange={(e) => setPublished(e.target.checked)} />
          <span className="grid gap-0.5">
            <span className="font-medium">{t("published")}</span>
            <span className="text-muted-foreground">{t("publishedHint")}</span>
          </span>
        </label>
        <Field id="careers-notice" label={t("notice")} type="url" inputMode="url" placeholder="https://" value={notice} onChange={(e) => setNotice(e.target.value)} hint={t("noticeHint")} error={error} maxLength={500} />
        <div className="grid gap-1.5">
          <Label htmlFor="careers-ai">{t("aiNotice")}</Label>
          <textarea id="careers-ai" rows={3} maxLength={1000} placeholder={t("aiNoticeDefault")} value={aiText} onChange={(e) => setAiText(e.target.value)} aria-describedby="careers-ai-hint" className={textarea} />
          <p id="careers-ai-hint" className="text-xs text-muted-foreground">
            {t("aiNoticeHint")}
          </p>
        </div>
        <div>
          <Button type="submit" disabled={!dirty || pending}>
            {t("save")}
          </Button>
        </div>
      </form>

      <section aria-labelledby="careers-share" className="grid gap-3">
        <h3 id="careers-share" className="text-sm font-semibold">
          {t("shareTitle")}
        </h3>
        {!saved.published && <p className="text-sm text-muted-foreground">{t("shareOff")}</p>}
        <div className="flex flex-wrap items-center gap-2">
          <code className="min-w-0 flex-1 truncate rounded-md border bg-surface-subtle px-3 py-2 text-sm">{url}</code>
          <Button type="button" variant="secondary" onClick={() => void copy(url)}>
            <CopyIcon aria-hidden />
            {t("copyLink")}
          </Button>
          {saved.published && (
            <Button variant="ghost" asChild>
              <a href={saved.path} target="_blank" rel="noopener noreferrer">
                <ExternalLinkIcon aria-hidden />
                {t("open")}
              </a>
            </Button>
          )}
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="careers-embed">{t("embed")}</Label>
          <textarea id="careers-embed" readOnly rows={3} value={embed} className={`${textarea} font-mono text-xs`} aria-describedby="careers-embed-hint" />
          <div className="flex flex-wrap items-center gap-3">
            <Button type="button" variant="secondary" size="sm" onClick={() => void copy(embed)}>
              <CopyIcon aria-hidden />
              {t("copyEmbed")}
            </Button>
            <p id="careers-embed-hint" className="text-xs text-muted-foreground">
              {t("embedHint")}
            </p>
          </div>
        </div>
        <p className="text-xs text-muted-foreground">{saved.turnstile ? t("botOn") : t("botOff")}</p>
      </section>
    </div>
  );
}
