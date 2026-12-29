"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { Building2Icon, CornerDownRightIcon, PlusIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { Field } from "@/components/form";
import { FormSheet } from "@/components/form-sheet";
import { Button } from "@/components/ui/button";
import { NoMatch, SearchField, matchesSearch } from "@/components/list-view";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import { withUndo } from "@/lib/undo";
import { RowMenu } from "@/components/row-menu";
import { useRun } from "@/lib/use-run";

type Unit = Schemas["BusinessUnit"];
// What the sheet is doing: adding (optionally inside a parent) or renaming.
type Editing = { unit?: Unit; parentId: string | null } | null;

// canManage: holds bu.manage. Each unit's can_manage says whether it is within their reach;
// only whole-workspace access may add top-level units.
export function UnitList({ units, canManage, wholeWorkspace }: { units: Unit[]; canManage: boolean; wholeWorkspace: boolean }) {
  const t = useTranslations("units");
  const c = useTranslations("common");
  const { run } = useRun();
  const [editing, setEditing] = useState<Editing>(null);
  const [hidden, setHidden] = useState<string[]>([]);
  const [search, setSearch] = useState("");

  const visible = units.filter((u) => !hidden.includes(u.id));
  const tops = visible.filter((u) => !u.parent_id);
  const subs = (id: string) => visible.filter((u) => u.parent_id === id);
  // Where a new unit may go: top level (whole workspace only) or under a unit in reach.
  const parents = tops.filter((u) => u.can_manage);
  const canAdd = canManage && (wholeWorkspace || parents.length > 0);
  // Search: a matching unit keeps all its sub-units; otherwise only matching sub-units show.
  const shownSubs = (u: Unit) => (matchesSearch(u.name, search) ? subs(u.id) : subs(u.id).filter((s) => matchesSearch(s.name, search)));
  const shownTops = tops.filter((u) => matchesSearch(u.name, search) || shownSubs(u).length > 0);

  function remove(u: Unit) {
    setHidden((h) => [...h, u.id]);
    const restore = () => setHidden((h) => h.filter((id) => id !== u.id));
    withUndo({
      message: t("deleted", { name: u.name }),
      undoLabel: c("undo"),
      undo: restore,
      commit: async () => {
        const err = await run(() => api.DELETE("/business-units/{bu_id}", { params: { path: { bu_id: u.id } } }));
        if (err) {
          restore();
          toast.error(err);
        }
      },
    });
  }

  const menu = (u: Unit) =>
    u.can_manage && (
      <RowMenu
        name={u.name}
        items={[
          { label: c("edit"), onSelect: () => setEditing({ unit: u, parentId: u.parent_id ?? null }) },
          ...(u.parent_id ? [] : [{ label: t("addSub"), onSelect: () => setEditing({ parentId: u.id }) }]),
          { label: c("delete"), onSelect: () => remove(u), destructive: true },
        ]}
      />
    );

  const addButton = canAdd && (
    <Button onClick={() => setEditing({ parentId: wholeWorkspace ? null : parents[0].id })}>
      <PlusIcon aria-hidden />
      {t("add")}
    </Button>
  );

  return (
    <section className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-prose text-sm text-muted-foreground">{t("body")}</p>
        {tops.length > 0 && (
          <div className="flex w-full flex-wrap items-center gap-3 sm:w-auto">
          <SearchField label={t("search")} value={search} onChange={setSearch} className="min-w-0 flex-1 sm:w-64 sm:flex-none" />
          {addButton}
        </div>
        )}
      </div>

      {tops.length === 0 ? (
        <EmptyState icon={Building2Icon} title={t("emptyTitle")} body={t("emptyBody")} action={addButton} />
      ) : shownTops.length === 0 ? (
        <NoMatch>{c("noMatch")}</NoMatch>
      ) : (
        <ul className="grid gap-3">
          {shownTops.map((u) => (
            <li key={u.id} className="rounded-lg border bg-surface">
              <div className="flex items-center gap-3 p-4">
                <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-surface-subtle text-muted-foreground">
                  <Building2Icon className="size-4" aria-hidden />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium break-words">{u.name}</p>
                  <p className="text-xs text-muted-foreground">{t("subCount", { count: subs(u.id).length })}</p>
                </div>
                {menu(u)}
              </div>
              {shownSubs(u).length > 0 && (
                <ul className="divide-y border-t">
                  {shownSubs(u).map((s) => (
                    <li key={s.id} className="flex items-center gap-3 py-2 ps-7 pe-4">
                      <CornerDownRightIcon className="size-4 shrink-0 text-subtle-foreground" aria-hidden />
                      <span className="min-w-0 flex-1 text-sm break-words">{s.name}</span>
                      {menu(s)}
                    </li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ul>
      )}

      {canManage && editing && (
        <UnitSheet
          key={editing.unit?.id ?? `new-${editing.parentId}`}
          editing={editing}
          parents={parents}
          topLevel={wholeWorkspace}
          onClose={() => setEditing(null)}
        />
      )}
    </section>
  );
}

function UnitSheet({
  editing,
  parents,
  topLevel,
  onClose,
}: {
  editing: NonNullable<Editing>;
  parents: Unit[];
  topLevel: boolean;
  onClose: () => void;
}) {
  const t = useTranslations("units");
  const c = useTranslations("common");
  const f = useTranslations("form");
  const { run, pending } = useRun();
  const { unit } = editing;
  const [name, setName] = useState(unit?.name ?? "");
  const [parentId, setParentId] = useState(editing.parentId ?? "");
  const [error, setError] = useState<string>();

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError(f("required"));
    const body = { name: name.trim(), parent_id: parentId || null };
    const err = await run(() =>
      unit
        ? api.PATCH("/business-units/{bu_id}", { params: { path: { bu_id: unit.id } }, body })
        : api.POST("/business-units", { body }),
    );
    if (err) return setError(err);
    onClose();
  }

  return (
    <FormSheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={unit ? t("editTitle") : t("addTitle")}
      description={unit ? undefined : t("body")}
      submitLabel={unit ? c("save") : t("add")}
      pending={pending}
      onSubmit={submit}
    >
      <Field
        id="unit-name"
        label={t("name")}
        placeholder={t("namePlaceholder")}
        maxLength={120}
        autoComplete="off"
        value={name}
        onChange={(e) => setName(e.target.value)}
        error={error}
      />
      {!unit && (
        <div className="grid gap-1.5">
          <Label htmlFor="unit-parent">{t("parent")}</Label>
          <Select id="unit-parent" value={parentId} onChange={(e) => setParentId(e.target.value)}>
            {topLevel && <option value="">{t("parentNone")}</option>}
            {parents.map((u) => (
              <option key={u.id} value={u.id}>
                {u.name}
              </option>
            ))}
          </Select>
        </div>
      )}
    </FormSheet>
  );
}
