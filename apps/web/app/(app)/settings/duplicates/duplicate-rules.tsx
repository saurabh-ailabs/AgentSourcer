"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { LockIcon, PlusIcon, TrashIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

type Field = Schemas["DuplicateRules"]["rules"][number][number];
const FIELDS: Field[] = ["email", "phone", "link", "name", "company", "location"];
const IDENTITY = new Set<Field>(["email", "phone", "link", "name"]);
const DEFAULTS: Field[][] = [["email"], ["phone"], ["link"], ["name", "company"], ["name", "location"]];

// How this workspace recognises the same person (PRD §6.4). Each rule is a set of fields that
// must all match; any one rule matching makes a duplicate. Used by manual add, resume upload
// and Excel import alike, from the moment it is saved (earlier decisions stay as they are).
export function DuplicateRules({ rules: initial, canEdit }: { rules: Field[][] | null; canEdit: boolean }) {
  const t = useTranslations("duplicateRules");
  const [rules, setRules] = useState(initial ?? []);
  const [pending, setPending] = useState(false);
  if (!initial) return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;

  const toggle = (i: number, f: Field) => setRules((rs) => rs.map((r, k) => (k !== i ? r : r.includes(f) ? r.filter((x) => x !== f) : [...r, f])));
  const broken = rules.findIndex((r) => !r.some((f) => IDENTITY.has(f)));

  async function save() {
    if (broken >= 0) return;
    setPending(true);
    const { data } = await api.PUT("/settings/duplicates", { body: { rules } });
    setPending(false);
    if (!data) return toast.error(t("failed"));
    setRules(data.rules);
    toast.success(t("saved"));
  }

  return (
    <div className="grid max-w-2xl gap-6">
      <div>
        <h2 className="text-base font-semibold">{t("title")}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("body")}</p>
      </div>
      <ol className="grid gap-3">
        {rules.map((r, i) => (
          <li key={i} className="grid gap-3 rounded-lg border bg-surface p-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-medium">{r.length ? t("ruleSummary", { fields: r.map((f) => t(`field.${f}`)).join(t("and")) }) : t("emptyRule")}</h3>
              {canEdit && rules.length > 1 && (
                <Button type="button" size="icon" variant="ghost" aria-label={t("remove", { n: i + 1 })} onClick={() => setRules((rs) => rs.filter((_, k) => k !== i))}>
                  <TrashIcon aria-hidden />
                </Button>
              )}
            </div>
            <fieldset className="flex flex-wrap gap-x-5 gap-y-1" disabled={!canEdit}>
              <legend className="sr-only">{t("fieldsOf", { n: i + 1 })}</legend>
              {FIELDS.map((f) => (
                <label key={f} className="flex min-h-11 items-center gap-2 text-sm">
                  <input type="checkbox" checked={r.includes(f)} onChange={() => toggle(i, f)} className="size-4 accent-primary" />
                  {t(`field.${f}`)}
                </label>
              ))}
            </fieldset>
            {i === broken && (
              <p role="alert" className="text-sm text-danger">
                {t("needsIdentity")}
              </p>
            )}
          </li>
        ))}
      </ol>
      {canEdit && (
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="secondary" disabled={rules.length >= 10} onClick={() => setRules((rs) => [...rs, ["name"]])}>
            <PlusIcon aria-hidden />
            {t("add")}
          </Button>
          <Button type="button" variant="ghost" onClick={() => setRules(DEFAULTS)}>
            {t("reset")}
          </Button>
          <Button type="button" className="ms-auto" disabled={pending || broken >= 0} onClick={() => void save()}>
            {t("save")}
          </Button>
        </div>
      )}
      <p className="text-xs text-muted-foreground">{t("note")}</p>
    </div>
  );
}
