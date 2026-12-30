"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { LockIcon, PlusIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

type Field = Schemas["DuplicateRules"]["rules"][number][number];
const FIELDS: Field[] = ["email", "phone", "link", "name", "company", "location"];
const IDENTITY = new Set<Field>(["email", "phone", "link", "name"]);
const DEFAULTS: Field[][] = [["email"], ["phone"], ["link"], ["name", "company"], ["name", "location"]];
const PRESETS: Field[][] = [...DEFAULTS, ["name", "company", "location"], ["name"]];
const key = (r: Field[]) => FIELDS.filter((f) => r.includes(f)).join("+");

// How this workspace recognises the same person (PRD §6.4). Each rule is a set of fields that
// must all match; any one ticked rule matching makes a duplicate. Used by manual add, resume
// upload and Excel import alike, from the moment it is saved (earlier decisions stay as they are).
export function DuplicateRules({ rules: initial, canEdit }: { rules: Field[][] | null; canEdit: boolean }) {
  const t = useTranslations("duplicateRules");
  const [on, setOn] = useState(() => new Set((initial ?? []).map(key)));
  // Combinations the user made stay listed (ticked or not) until the page is left.
  const [custom, setCustom] = useState(() => (initial ?? []).filter((r) => !PRESETS.some((p) => key(p) === key(r))));
  const [draft, setDraft] = useState<Field[]>([]);
  const [pending, setPending] = useState(false);
  if (!initial) return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;

  const items = [...PRESETS, ...custom];
  const label = (r: Field[]) => {
    const s = FIELDS.filter((f) => r.includes(f)).map((f) => t(`match.${f}`)).join(" + ");
    return s.charAt(0).toLocaleUpperCase() + s.slice(1);
  };
  const toggle = (k: string) => setOn((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const draftKey = key(draft);
  const draftOk = draft.some((f) => IDENTITY.has(f)) && !items.some((r) => key(r) === draftKey);

  function addDraft() {
    setCustom((c) => [...c, draft]);
    setOn((s) => new Set(s).add(draftKey));
    setDraft([]);
  }

  async function save() {
    setPending(true);
    const rules = items.filter((r) => on.has(key(r)));
    const { data } = await api.PUT("/settings/duplicates", { body: { rules } });
    setPending(false);
    if (!data) return toast.error(t("failed"));
    toast.success(t("saved"));
  }

  return (
    <div className="grid max-w-2xl gap-6">
      <div>
        <h2 className="text-base font-semibold">{t("title")}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("body")}</p>
      </div>
      <fieldset className="grid gap-1 rounded-lg border bg-surface p-4" disabled={!canEdit}>
        <legend className="px-1 text-sm font-medium">{t("listTitle")}</legend>
        {items.map((r) => {
          const k = key(r);
          return (
            <label key={k} className="flex min-h-11 items-center gap-3 text-sm">
              <input type="checkbox" checked={on.has(k)} onChange={() => toggle(k)} className="size-4 accent-primary" />
              <span>{label(r)}</span>
              {k === "name" && <span className="text-xs text-muted-foreground">{t("loose")}</span>}
            </label>
          );
        })}
      </fieldset>
      {canEdit && (
        <fieldset className="grid gap-2 rounded-lg border p-4">
          <legend className="px-1 text-sm font-medium">{t("add")}</legend>
          <p className="text-sm text-muted-foreground">{t("addBody")}</p>
          <div className="flex flex-wrap gap-x-5 gap-y-1">
            {FIELDS.map((f) => (
              <label key={f} className="flex min-h-11 items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={draft.includes(f)}
                  onChange={() => setDraft((d) => (d.includes(f) ? d.filter((x) => x !== f) : [...d, f]))}
                  className="size-4 accent-primary"
                />
                {t(`field.${f}`)}
              </label>
            ))}
          </div>
          {draft.length > 0 && !draft.some((f) => IDENTITY.has(f)) && <p className="text-sm text-danger">{t("needsIdentity")}</p>}
          <div>
            <Button type="button" variant="secondary" disabled={!draftOk || on.size >= 10} onClick={addDraft}>
              <PlusIcon aria-hidden />
              {draft.length ? t("addThis", { rule: label(draft) }) : t("addButton")}
            </Button>
          </div>
        </fieldset>
      )}
      {canEdit && (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="ghost" onClick={() => setOn(new Set(DEFAULTS.map(key)))}>
            {t("reset")}
          </Button>
          {on.size === 0 && <p className="text-sm text-danger">{t("pickOne")}</p>}
          <Button type="button" className="ms-auto" disabled={pending || on.size === 0} onClick={() => void save()}>
            {t("save")}
          </Button>
        </div>
      )}
      <p className="text-xs text-muted-foreground">{t("note")}</p>
    </div>
  );
}
