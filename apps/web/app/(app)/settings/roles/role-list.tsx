"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { LockIcon, PlusIcon, ShieldCheckIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { Field } from "@/components/form";
import { FormSheet } from "@/components/form-sheet";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { NoMatch, SearchField, matchesSearch } from "@/components/list-view";
import { api } from "@/lib/api";
import { withUndo } from "@/lib/undo";
import { RowMenu } from "@/components/row-menu";
import { useRun } from "@/lib/use-run";

type Role = Schemas["Role"];
type Scope = Role["scope"];

const SCOPES: Scope[] = ["tenant", "bu", "team", "own_assigned"];
// DATA_MODEL A.6, grouped for reading. The API rejects anything not in this list.
const GROUPS = {
  admin: ["users.manage", "roles.manage", "billing.manage", "careers.manage", "integrations.manage"],
  org: ["bu.manage", "teams.manage"],
  setup: ["processes.edit", "jobs.edit", "events.edit"],
  work: ["sourcing.run", "pipeline.move", "feedback.give", "comms.send", "candidates.view", "dashboards.view"],
  sensitive: ["contacts.view", "salary.view"],
  data: ["data.export", "audit.view"],
} as const;

// next-intl reads dots as nesting, so "users.manage" is stored as "users_manage".
const key = (permission: string) => permission.replace(".", "_");

// What the sheet edits: an existing role, or a new one (blank or copied).
type Draft = { id?: string; name: string; scope: Scope; permissions: string[] };

// A platform admin may edit even the Tenant admin role (PRD §3.1); for everyone else it is locked.
export function RoleList({ roles, canManage, platformAdmin = false }: { roles: Role[]; canManage: boolean; platformAdmin?: boolean }) {
  const t = useTranslations("roles");
  const c = useTranslations("common");
  const { run } = useRun();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [hidden, setHidden] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const shown = roles.filter((r) => !hidden.includes(r.id) && matchesSearch(r.name, search));

  function remove(role: Role) {
    setHidden((h) => [...h, role.id]);
    const restore = () => setHidden((h) => h.filter((id) => id !== role.id));
    withUndo({
      message: t("deleted", { name: role.name }),
      undoLabel: c("undo"),
      undo: restore,
      commit: async () => {
        const err = await run(() => api.DELETE("/roles/{role_id}", { params: { path: { role_id: role.id } } }));
        if (err) {
          restore();
          toast.error(err);
        }
      },
    });
  }

  async function reset(role: Role) {
    const err = await run(() => api.POST("/roles/{role_id}/reset", { params: { path: { role_id: role.id } } }));
    if (err) toast.error(err);
    else toast.success(t("resetDone", { name: role.name }));
  }

  return (
    <section className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-prose text-sm text-muted-foreground">{t("body")}</p>
        <div className="flex w-full flex-wrap items-center gap-3 sm:w-auto">
          <SearchField label={t("search")} value={search} onChange={setSearch} className="min-w-0 flex-1 sm:w-64 sm:flex-none" />
          {canManage && (
            <Button onClick={() => setDraft({ name: "", scope: "tenant", permissions: [] })}>
              <PlusIcon aria-hidden />
              {t("add")}
            </Button>
          )}
        </div>
      </div>

      {shown.length === 0 && <NoMatch>{c("noMatch")}</NoMatch>}
      <ul className="divide-y rounded-lg border bg-surface empty:hidden">
        {shown
          .map((role) => {
            const locked = role.system_key === "tenant_admin" && !platformAdmin;
            const copy = () =>
              setDraft({ name: c("copyOf", { name: role.name }), scope: role.scope, permissions: role.permissions });
            return (
              <li key={role.id} className="flex items-center gap-3 p-4">
                <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-surface-subtle text-muted-foreground">
                  {locked ? <LockIcon className="size-4" aria-hidden /> : <ShieldCheckIcon className="size-4" aria-hidden />}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                    <span className="break-words">{role.name}</span>
                    {role.system_key && (
                      <StatusBadge icon={locked ? LockIcon : ShieldCheckIcon} label={locked ? t("locked") : t("builtIn")} tone="muted" />
                    )}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {t(`scopes.${role.scope}`)} · {t("permissionCount", { count: role.permissions.length })}
                  </p>
                </div>
                <p className="hidden shrink-0 text-sm text-muted-foreground sm:block">{t("people", { count: role.member_count })}</p>
                {canManage && (
                  <RowMenu
                    name={role.name}
                    items={[
                      ...(locked ? [] : [{ label: c("edit"), onSelect: () => setDraft({ ...role }) }]),
                      { label: c("duplicate"), onSelect: copy },
                      ...(role.system_key && !locked ? [{ label: t("reset"), onSelect: () => void reset(role) }] : []),
                      ...(role.system_key ? [] : [{ label: c("delete"), onSelect: () => remove(role), destructive: true }]),
                    ]}
                  />
                )}
              </li>
            );
          })}
      </ul>
      {canManage && !platformAdmin && <p className="text-xs text-muted-foreground">{t("lockedHint")}</p>}

      {canManage && draft && <RoleSheet key={draft.id ?? "new"} draft={draft} onClose={() => setDraft(null)} />}
    </section>
  );
}

function RoleSheet({ draft, onClose }: { draft: Draft; onClose: () => void }) {
  const t = useTranslations("roles");
  const c = useTranslations("common");
  const f = useTranslations("form");
  const { run, pending } = useRun();
  const [name, setName] = useState(draft.name);
  const [scope, setScope] = useState<Scope>(draft.scope);
  const [picked, setPicked] = useState<string[]>(draft.permissions);
  const [error, setError] = useState<string>();
  const toggle = (p: string) => setPicked((all) => (all.includes(p) ? all.filter((x) => x !== p) : [...all, p]));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError(f("required"));
    const body = { name: name.trim(), scope, permissions: picked };
    const err = await run(() =>
      draft.id
        ? api.PUT("/roles/{role_id}", { params: { path: { role_id: draft.id } }, body })
        : api.POST("/roles", { body }),
    );
    if (err) return setError(err);
    toast.success(c("saved"));
    onClose();
  }

  return (
    <FormSheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={draft.id ? t("editTitle") : t("addTitle")}
      description={t("body")}
      submitLabel={draft.id ? c("save") : t("add")}
      pending={pending}
      onSubmit={submit}
    >
      <Field
        id="role-name"
        label={t("name")}
        placeholder={t("namePlaceholder")}
        maxLength={80}
        autoComplete="off"
        value={name}
        onChange={(e) => setName(e.target.value)}
        error={error}
      />

      <fieldset className="grid gap-2">
        <legend className="mb-1.5 text-sm font-medium">{t("scope")}</legend>
        {SCOPES.map((s) => (
          <label
            key={s}
            className="flex cursor-pointer items-start gap-3 rounded-md border p-3 has-checked:border-primary has-checked:bg-primary/5"
          >
            <input
              type="radio"
              name="role-scope"
              className="mt-0.5 size-4 accent-primary"
              checked={scope === s}
              onChange={() => setScope(s)}
            />
            <span className="grid gap-0.5">
              <span className="text-sm font-medium">{t(`scopes.${s}`)}</span>
              <span className="text-xs text-muted-foreground">{t(`scopeHints.${s}`)}</span>
            </span>
          </label>
        ))}
      </fieldset>

      <fieldset className="grid gap-4">
        <legend className="mb-1.5 flex w-full items-center justify-between text-sm font-medium">
          {t("permissions")}
          <span className="text-xs font-normal text-muted-foreground">{t("permissionCount", { count: picked.length })}</span>
        </legend>
        {Object.entries(GROUPS).map(([group, perms]) => (
          <div key={group} className="grid gap-1">
            <p className="text-xs font-medium text-muted-foreground">{t(`groups.${group as keyof typeof GROUPS}`)}</p>
            <ul className="divide-y rounded-md border">
              {perms.map((p) => (
                <li key={p}>
                  <label className="flex min-h-11 cursor-pointer items-start gap-3 px-3 py-2.5 hover:bg-surface-subtle">
                    <input
                      type="checkbox"
                      className="mt-0.5 size-4 shrink-0 accent-primary"
                      checked={picked.includes(p)}
                      onChange={() => toggle(p)}
                    />
                    <span className="grid gap-0.5">
                      <span className="text-sm font-medium">{t(`perm.${key(p)}`)}</span>
                      <span className="text-xs text-muted-foreground">{t(`permHint.${key(p)}`)}</span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </fieldset>
    </FormSheet>
  );
}
