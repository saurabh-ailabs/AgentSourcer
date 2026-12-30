"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { CopyIcon, ExternalLinkIcon, PlusIcon, Trash2Icon } from "lucide-react";
import type { Schemas } from "api-client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";

type Posting = Schemas["Posting"];
type Question = Schemas["Question"];
const MAX_QUESTIONS = 5;

// The job on the careers page (PRD §6.7): shown or not, up to five apply questions, its public
// link, and the signed-in person's own referral link.
export function JobCareers({ jobId, canEdit }: { jobId: string; canEdit: boolean }) {
  const t = useTranslations("jobs.careers");
  const [saved, setSaved] = useState<Posting | null>(null);
  const [isPublic, setIsPublic] = useState(false);
  const [questions, setQuestions] = useState<Question[]>([]);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    void api.GET("/jobs/{job_id}/posting", { params: { path: { job_id: jobId } } }).then(({ data }) => {
      if (!data) return;
      setSaved(data);
      setIsPublic(data.is_public);
      setQuestions(data.questions);
    });
  }, [jobId]);
  if (!saved) return <p className="text-sm text-subtle-foreground">{t("loading")}</p>;

  const dirty = isPublic !== saved.is_public || JSON.stringify(questions) !== JSON.stringify(saved.questions);
  const valid = questions.every((q) => q.label.trim());
  const live = saved.is_public && saved.page_published && saved.job_open && saved.path;

  async function save() {
    setPending(true);
    const { data } = await api.PUT("/jobs/{job_id}/posting", { params: { path: { job_id: jobId } }, body: { is_public: isPublic, questions: questions.map((q) => ({ ...q, label: q.label.trim() })) } });
    setPending(false);
    if (!data) return toast.error(t("failed"));
    setSaved(data);
    setQuestions(data.questions);
    toast.success(t("saved"));
  }

  async function copyReferral() {
    const { data } = await api.POST("/jobs/{job_id}/referral-link", { params: { path: { job_id: jobId } } });
    if (!data) return toast.error(t("failed"));
    await navigator.clipboard.writeText(`${window.location.origin}${data.path}`);
    toast.success(t("referralCopied"));
  }

  const update = (i: number, patch: Partial<Question>) => setQuestions(questions.map((q, j) => (j === i ? { ...q, ...patch } : q)));
  return (
    <div className="grid gap-3">
      {canEdit ? (
        <label className="flex min-h-11 items-start gap-3 text-sm">
          <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-primary" checked={isPublic} onChange={(e) => setIsPublic(e.target.checked)} />
          <span>{t("public")}</span>
        </label>
      ) : (
        <p className="text-sm">{saved.is_public ? t("isPublic") : t("notPublic")}</p>
      )}
      {saved.is_public && !saved.page_published && <p className="text-xs text-muted-foreground">{t("pageOff")}</p>}
      {saved.is_public && !saved.job_open && <p className="text-xs text-muted-foreground">{t("jobClosed")}</p>}

      <fieldset className="grid gap-2">
        <legend className="mb-1 text-sm text-muted-foreground">{t("questions")}</legend>
        {questions.length === 0 && <p className="text-sm text-subtle-foreground">{t("noQuestions")}</p>}
        {canEdit
          ? questions.map((q, i) => (
              <div key={q.id} className="grid gap-1.5 rounded-md border p-2">
                <Input aria-label={t("questionLabel", { n: i + 1 })} value={q.label} maxLength={300} placeholder={t("questionPlaceholder")} onChange={(e) => update(i, { label: e.target.value })} />
                <div className="flex items-center justify-between gap-2">
                  <label className="flex min-h-11 items-center gap-2 text-sm md:min-h-8">
                    <input type="checkbox" className="size-4 accent-primary" checked={q.required} onChange={(e) => update(i, { required: e.target.checked })} />
                    {t("required")}
                  </label>
                  <Button type="button" variant="ghost" size="icon" aria-label={t("remove", { n: i + 1 })} onClick={() => setQuestions(questions.filter((_, j) => j !== i))}>
                    <Trash2Icon aria-hidden />
                  </Button>
                </div>
              </div>
            ))
          : questions.map((q) => (
              <p key={q.id} className="text-sm break-words">
                {q.label}
                {q.required && <span className="text-muted-foreground"> · {t("required")}</span>}
              </p>
            ))}
        {canEdit && questions.length < MAX_QUESTIONS && (
          <Button type="button" variant="ghost" size="sm" className="justify-self-start" onClick={() => setQuestions([...questions, { id: crypto.randomUUID().replaceAll("-", "").slice(0, 8), label: "", required: false }])}>
            <PlusIcon aria-hidden />
            {t("addQuestion")}
          </Button>
        )}
      </fieldset>

      {canEdit && (
        <Button type="button" className="justify-self-start" disabled={!dirty || !valid || pending} onClick={() => void save()}>
          {t("save")}
        </Button>
      )}

      <div className="flex flex-wrap gap-2 border-t pt-3">
        {live && (
          <Button variant="secondary" size="sm" asChild>
            <a href={saved.path!} target="_blank" rel="noopener noreferrer">
              <ExternalLinkIcon aria-hidden />
              {t("open")}
            </a>
          </Button>
        )}
        <Button type="button" variant="secondary" size="sm" onClick={() => void copyReferral()}>
          <CopyIcon aria-hidden />
          {t("copyReferral")}
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">{t("referralHint")}</p>
    </div>
  );
}
