"use client";

import { useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { ListOrderedIcon, Loader2Icon, LockIcon, MailIcon, PlusIcon, Trash2Icon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { FormSheet } from "@/components/form-sheet";
import { MergeFields } from "@/components/merge-fields";
import { RowMenu } from "@/components/row-menu";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { withUndo } from "@/lib/undo";

type Template = Schemas["EmailTemplate"];
type Sequence = Schemas["Sequence"];
type Rule = Schemas["ContactRule"];
type Data = { templates: Template[]; sequences: Sequence[]; rule: Rule };

// 409 details from the API are short keys; anything else is a generic failure.
function useErrorText() {
  const t = useTranslations("email.errors");
  return (error: unknown) => {
    const key = (error as { detail?: unknown } | undefined)?.detail;
    return typeof key === "string" && t.has(key as "generic") ? t(key as "generic") : t("generic");
  };
}

// Email templates with merge fields, outreach sequences built from shared templates, and the
// workspace's contact rule (PRD Â§15, Â§6.8).
export function EmailSettings({ data, canRule }: { data: Data | null; canRule: boolean }) {
  const t = useTranslations("email");
  const errorText = useErrorText();
  const [templates, setTemplates] = useState(data?.templates ?? []);
  const [sequences, setSequences] = useState(data?.sequences ?? []);
  const [editing, setEditing] = useState<Template | "new" | null>(null);
  const [editingSeq, setEditingSeq] = useState<Sequence | "new" | null>(null);
  if (!data) return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;
  const shared = templates.filter((x) => x.visibility === "tenant");

  function removeTemplate(x: Template) {
    setTemplates((all) => all.filter((y) => y.id !== x.id));
    withUndo({
      message: t("templates.deleted", { name: x.name }),
      undoLabel: t("undo"),
      undo: () => setTemplates((all) => [...all, x].sort((a, b) => a.name.localeCompare(b.name))),
      commit: async () => {
        const { error, response } = await api.DELETE("/email-templates/{template_id}", { params: { path: { template_id: x.id } } });
        if (response.ok) return;
        setTemplates((all) => [...all, x].sort((a, b) => a.name.localeCompare(b.name)));
        toast.error(errorText(error));
      },
    });
  }

  function removeSequence(q: Sequence) {
    setSequences((all) => all.filter((y) => y.id !== q.id));
    withUndo({
      message: t("sequences.deleted", { name: q.name }),
      undoLabel: t("undo"),
      undo: () => setSequences((all) => [...all, q].sort((a, b) => a.name.localeCompare(b.name))),
      commit: async () => {
        const { error, response } = await api.DELETE("/sequences/{sequence_id}", { params: { path: { sequence_id: q.id } } });
        if (response.ok) return;
        setSequences((all) => [...all, q].sort((a, b) => a.name.localeCompare(b.name)));
        toast.error(errorText(error));
      },
    });
  }

  return (
    <div className="grid max-w-2xl gap-10">
      <section aria-labelledby="templates-title" className="grid gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 id="templates-title" className="text-base font-semibold">
              {t("templates.title")}
            </h2>
            <p className="mt-1 text-sm text-muted-foreground">{t("templates.body")}</p>
          </div>
          <Button type="button" onClick={() => setEditing("new")}>
            <PlusIcon aria-hidden />
            {t("templates.new")}
          </Button>
        </div>
        {templates.length ? (
          <ul className="divide-y rounded-lg border bg-surface">
            {templates.map((x) => (
              <li key={x.id} className="flex items-center gap-3 p-3 ps-4">
                <div className="grid min-w-0 flex-1 gap-0.5">
                  <p className="text-sm font-medium break-words">{x.name}</p>
                  <p className="truncate text-sm text-muted-foreground">{x.subject}</p>
                </div>
                <StatusBadge icon={x.visibility === "tenant" ? MailIcon : LockIcon} label={t(`visibility.${x.visibility}`)} tone={x.visibility === "tenant" ? "info" : "muted"} />
                {x.can_edit && (
                  <RowMenu
                    name={x.name}
                    items={[
                      { label: t("edit"), onSelect: () => setEditing(x) },
                      { label: t("delete"), onSelect: () => removeTemplate(x), destructive: true },
                    ]}
                  />
                )}
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState icon={MailIcon} title={t("templates.emptyTitle")} body={t("templates.emptyBody")} />
        )}
      </section>

      <section aria-labelledby="sequences-title" className="grid gap-4 border-t pt-8">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 id="sequences-title" className="text-base font-semibold">
              {t("sequences.title")}
            </h2>
            <p className="mt-1 text-sm text-muted-foreground">{t("sequences.body")}</p>
          </div>
          <Button type="button" variant="secondary" disabled={!shared.length} onClick={() => setEditingSeq("new")}>
            <PlusIcon aria-hidden />
            {t("sequences.new")}
          </Button>
        </div>
        {!shared.length && <p className="text-sm text-muted-foreground">{t("sequences.needShared")}</p>}
        {sequences.length > 0 && (
          <ul className="divide-y rounded-lg border bg-surface">
            {sequences.map((q) => (
              <li key={q.id} className="flex items-center gap-3 p-3 ps-4">
                <div className="grid min-w-0 flex-1 gap-0.5">
                  <p className="text-sm font-medium break-words">{q.name}</p>
                  <p className="text-sm text-muted-foreground">{t("sequences.summary", { steps: q.steps.length, running: q.running })}</p>
                </div>
                {!q.active && <StatusBadge icon={ListOrderedIcon} label={t("sequences.off")} tone="muted" />}
                {q.can_edit && (
                  <RowMenu
                    name={q.name}
                    items={[
                      { label: t("edit"), onSelect: () => setEditingSeq(q) },
                      { label: t("delete"), onSelect: () => removeSequence(q), destructive: true },
                    ]}
                  />
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      {canRule && <ContactRuleForm initial={data.rule} />}

      <TemplateSheet
        key={editing === null ? "tpl-closed" : editing === "new" ? "tpl-new" : editing.id}
        template={editing}
        onClose={() => setEditing(null)}
        onSaved={(x) => setTemplates((all) => [...all.filter((y) => y.id !== x.id), x].sort((a, b) => a.name.localeCompare(b.name)))}
      />
      <SequenceSheet
        key={editingSeq === null ? "seq-closed" : editingSeq === "new" ? "seq-new" : editingSeq.id}
        sequence={editingSeq}
        templates={shared}
        onClose={() => setEditingSeq(null)}
        onSaved={(q) => setSequences((all) => [...all.filter((y) => y.id !== q.id), q].sort((a, b) => a.name.localeCompare(b.name)))}
      />
    </div>
  );
}

function TemplateSheet({ template, onClose, onSaved }: { template: Template | "new" | null; onClose: () => void; onSaved: (x: Template) => void }) {
  const t = useTranslations("email");
  const errorText = useErrorText();
  const x = template && template !== "new" ? template : null;
  const [name, setName] = useState(x?.name ?? "");
  const [subject, setSubject] = useState(x?.subject ?? "");
  const [body, setBody] = useState(x?.body ?? "");
  const [visibility, setVisibility] = useState<Template["visibility"]>(x?.visibility ?? "private");
  const [errors, setErrors] = useState<{ name?: string; subject?: string; body?: string; form?: string }>({});
  const [pending, setPending] = useState(false);
  const bodyRef = useRef<HTMLTextAreaElement>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const req = t("required");
    const next = { name: name.trim() ? undefined : req, subject: subject.trim() ? undefined : req, body: body.trim() ? undefined : req };
    setErrors(next);
    if (next.name || next.subject || next.body) return;
    setPending(true);
    const payload = { body: { name: name.trim(), subject: subject.trim(), body, visibility } };
    const { data, error } = x ? await api.PUT("/email-templates/{template_id}", { params: { path: { template_id: x.id } }, ...payload }) : await api.POST("/email-templates", payload);
    setPending(false);
    if (!data) return setErrors({ form: errorText(error) });
    onSaved(data);
    toast.success(t("templates.saved"));
    onClose();
  }

  return (
    <FormSheet open={template !== null} onOpenChange={(o) => !o && onClose()} title={x ? t("templates.editTitle") : t("templates.newTitle")} submitLabel={t("save")} pending={pending} onSubmit={submit}>
      <TextField id="tpl-name" label={t("templates.name")} value={name} onChange={setName} error={errors.name} maxLength={120} />
      <TextField id="tpl-subject" label={t("subject")} value={subject} onChange={setSubject} error={errors.subject} maxLength={200} />
      <div className="grid gap-1.5">
        <Label htmlFor="tpl-body">{t("message")}</Label>
        <Textarea id="tpl-body" ref={bodyRef} rows={10} maxLength={20000} value={body} onChange={(e) => setBody(e.target.value)} aria-invalid={!!errors.body} aria-describedby={errors.body ? "tpl-body-error" : undefined} />
        {errors.body && (
          <p id="tpl-body-error" className="text-sm text-danger">
            {errors.body}
          </p>
        )}
      </div>
      <MergeFields target={bodyRef} onInsert={setBody} />
      <div className="grid gap-1.5">
        <Label htmlFor="tpl-visibility">{t("templates.who")}</Label>
        <Select id="tpl-visibility" value={visibility} onChange={(e) => setVisibility(e.target.value as Template["visibility"])}>
          <option value="private">{t("visibility.private")}</option>
          <option value="tenant">{t("visibility.tenant")}</option>
        </Select>
        <p className="text-xs text-muted-foreground">{t("templates.whoHint")}</p>
      </div>
      {errors.form && (
        <p role="alert" className="text-sm text-danger">
          {errors.form}
        </p>
      )}
    </FormSheet>
  );
}

function TextField({ id, label, value, onChange, error, maxLength }: { id: string; label: string; value: string; onChange: (v: string) => void; error?: string; maxLength: number }) {
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} value={value} maxLength={maxLength} onChange={(e) => onChange(e.target.value)} aria-invalid={!!error} aria-describedby={error ? `${id}-error` : undefined} />
      {error && (
        <p id={`${id}-error`} className="text-sm text-danger">
          {error}
        </p>
      )}
    </div>
  );
}

type StepDraft = { template_id: string; delay_days: number };

function SequenceSheet({ sequence, templates, onClose, onSaved }: { sequence: Sequence | "new" | null; templates: Template[]; onClose: () => void; onSaved: (q: Sequence) => void }) {
  const t = useTranslations("email");
  const errorText = useErrorText();
  const q = sequence && sequence !== "new" ? sequence : null;
  const [name, setName] = useState(q?.name ?? "");
  const [active, setActive] = useState(q?.active ?? true);
  const [steps, setSteps] = useState<StepDraft[]>(q?.steps.map((s) => ({ template_id: s.template_id, delay_days: s.delay_days })) ?? [{ template_id: templates[0]?.id ?? "", delay_days: 0 }]);
  const [errors, setErrors] = useState<{ name?: string; form?: string }>({});
  const [pending, setPending] = useState(false);
  const change = (i: number, patch: Partial<StepDraft>) => setSteps((all) => all.map((s, j) => (j === i ? { ...s, ...patch } : s)));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setErrors({ name: t("required") });
    setPending(true);
    const payload = { body: { name: name.trim(), active, steps: steps.map((s) => ({ ...s, delay_days: Math.min(90, Math.max(0, Math.round(s.delay_days) || 0)) })) } };
    const { data, error } = q ? await api.PUT("/sequences/{sequence_id}", { params: { path: { sequence_id: q.id } }, ...payload }) : await api.POST("/sequences", payload);
    setPending(false);
    if (!data) return setErrors({ form: errorText(error) });
    onSaved(data);
    toast.success(t("sequences.saved"));
    onClose();
  }

  return (
    <FormSheet open={sequence !== null} onOpenChange={(o) => !o && onClose()} title={q ? t("sequences.editTitle") : t("sequences.newTitle")} description={t("sequences.sheetBody")} submitLabel={t("save")} pending={pending} onSubmit={submit}>
      <TextField id="seq-name" label={t("sequences.name")} value={name} onChange={setName} error={errors.name} maxLength={120} />
      <label className="flex min-h-11 items-center gap-3 text-sm">
        <input type="checkbox" className="size-4 accent-primary" checked={active} onChange={(e) => setActive(e.target.checked)} />
        {t("sequences.active")}
      </label>
      <ol className="grid gap-3">
        {steps.map((s, i) => (
          <li key={i} className="grid gap-3 rounded-lg border p-3">
            <div className="flex items-center justify-between gap-2">
              <p className="text-sm font-medium">{t("sequences.step", { n: i + 1 })}</p>
              {steps.length > 1 && (
                <Button type="button" variant="ghost" size="icon" aria-label={t("sequences.removeStep", { n: i + 1 })} onClick={() => setSteps((all) => all.filter((_, j) => j !== i))}>
                  <Trash2Icon aria-hidden />
                </Button>
              )}
            </div>
            <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_10rem]">
              <div className="grid gap-1.5">
                <Label htmlFor={`seq-tpl-${i}`}>{t("sequences.template")}</Label>
                <Select id={`seq-tpl-${i}`} value={s.template_id} onChange={(e) => change(i, { template_id: e.target.value })}>
                  {templates.map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.name}
                    </option>
                  ))}
                </Select>
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor={`seq-delay-${i}`}>{i === 0 ? t("sequences.delayFirst") : t("sequences.delay")}</Label>
                <Input id={`seq-delay-${i}`} type="number" inputMode="numeric" min={0} max={90} value={s.delay_days} onChange={(e) => change(i, { delay_days: Number(e.target.value) })} />
              </div>
            </div>
          </li>
        ))}
      </ol>
      {steps.length < 10 && (
        <Button type="button" variant="secondary" className="justify-self-start" onClick={() => setSteps((all) => [...all, { template_id: templates[0]?.id ?? "", delay_days: 3 }])}>
          <PlusIcon aria-hidden />
          {t("sequences.addStep")}
        </Button>
      )}
      {errors.form && (
        <p role="alert" className="text-sm text-danger">
          {errors.form}
        </p>
      )}
    </FormSheet>
  );
}

function ContactRuleForm({ initial }: { initial: Rule }) {
  const t = useTranslations("email.rule");
  const errorText = useErrorText();
  const [rule, setRule] = useState(initial.rule);
  const [days, setDays] = useState(initial.days);
  const [pending, setPending] = useState(false);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setPending(true);
    const { data, error } = await api.PUT("/settings/contact-rule", { body: { rule, days: Math.min(365, Math.max(1, Math.round(days) || 14)) } });
    setPending(false);
    if (!data) return toast.error(errorText(error));
    setDays(data.days);
    toast.success(t("saved"));
  }

  return (
    <form onSubmit={save} aria-labelledby="rule-title" className="grid gap-4 border-t pt-8">
      <div>
        <h2 id="rule-title" className="text-base font-semibold">
          {t("title")}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("body")}</p>
      </div>
      <fieldset className="grid gap-2">
        <legend className="sr-only">{t("title")}</legend>
        {(["warn", "block"] as const).map((r) => (
          <label key={r} className="flex min-h-11 items-start gap-3 rounded-lg border p-3 text-sm has-checked:border-primary">
            <input type="radio" name="contact-rule" className="mt-0.5 size-4 accent-primary" checked={rule === r} onChange={() => setRule(r)} />
            <span className="grid gap-0.5">
              <span className="font-medium">{t(`${r}.label`)}</span>
              <span className="text-muted-foreground">{t(`${r}.body`)}</span>
            </span>
          </label>
        ))}
      </fieldset>
      {rule === "block" && (
        <div className="grid max-w-40 gap-1.5">
          <Label htmlFor="rule-days">{t("days")}</Label>
          <Input id="rule-days" type="number" inputMode="numeric" min={1} max={365} value={days} onChange={(e) => setDays(Number(e.target.value))} />
        </div>
      )}
      <div>
        <Button type="submit" disabled={pending}>
          {pending && <Loader2Icon className="animate-spin" aria-hidden />}
          {t("save")}
        </Button>
      </div>
    </form>
  );
}
