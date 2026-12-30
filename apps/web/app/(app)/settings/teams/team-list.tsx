"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { Building2Icon, PlusIcon, SearchIcon, UsersIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { Field } from "@/components/form";
import { FormSheet } from "@/components/form-sheet";
import { Avatar, AvatarFallback, AvatarGroup, AvatarGroupCount } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { NoMatch, SearchField, matchesSearch } from "@/components/list-view";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import { withUndo } from "@/lib/undo";
import { initials } from "@/lib/utils";
import { RowMenu } from "@/components/row-menu";
import { useRun } from "@/lib/use-run";

type Team = Schemas["Team"];
type Member = Schemas["Member"];
type Unit = Schemas["BusinessUnit"];

const nameOf = (m: Member) => m.full_name || m.email;

// canManage: holds teams.manage. Each team's can_manage says whether it is within their
// reach. New teams: anywhere with whole-workspace access, else only in a business unit in
// reach; "their teams" access edits existing teams only.
export function TeamList({
  teams,
  members,
  units,
  canManage,
  scope,
  reachBuIds,
}: {
  teams: Team[];
  members: Member[];
  units: Unit[];
  canManage: boolean;
  scope: Schemas["Profile"]["scope"];
  reachBuIds: string[];
}) {
  const t = useTranslations("teams");
  const c = useTranslations("common");
  const { run } = useRun();
  const [editing, setEditing] = useState<Team | "new" | null>(null);
  const [hidden, setHidden] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const byId = new Map(members.map((m) => [m.user_id, m]));
  const unitName = (id?: string | null) => units.find((u) => u.id === id)?.name;
  const visible = teams.filter((team) => !hidden.includes(team.id));
  const shown = visible.filter((team) => matchesSearch(`${team.name} ${unitName(team.bu_id) ?? ""}`, search));
  const placeable = scope === "tenant" ? units : scope === "bu" ? units.filter((u) => reachBuIds.includes(u.id)) : [];
  const canAdd = canManage && (scope === "tenant" || placeable.length > 0);

  function remove(team: Team) {
    setHidden((h) => [...h, team.id]);
    const restore = () => setHidden((h) => h.filter((id) => id !== team.id));
    withUndo({
      message: t("deleted", { name: team.name }),
      undoLabel: c("undo"),
      undo: restore,
      commit: async () => {
        const err = await run(() => api.DELETE("/teams/{team_id}", { params: { path: { team_id: team.id } } }));
        if (err) {
          restore();
          toast.error(err);
        }
      },
    });
  }

  const addButton = canAdd && (
    <Button onClick={() => setEditing("new")}>
      <PlusIcon aria-hidden />
      {t("add")}
    </Button>
  );

  return (
    <section className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-prose text-sm text-muted-foreground">{t("body")}</p>
        {visible.length > 0 && (
          <div className="flex w-full flex-wrap items-center gap-3 sm:w-auto">
          <SearchField label={t("search")} value={search} onChange={setSearch} className="min-w-0 flex-1 sm:w-64 sm:flex-none" />
          {addButton}
        </div>
        )}
      </div>

      {visible.length === 0 ? (
        <EmptyState icon={UsersIcon} title={t("emptyTitle")} body={t("emptyBody")} action={addButton} />
      ) : shown.length === 0 ? (
        <NoMatch>{c("noMatch")}</NoMatch>
      ) : (
        <ul className="grid gap-3 md:grid-cols-2">
          {shown.map((team) => {
            const people = team.member_ids.flatMap((id) => byId.get(id) ?? []);
            const lead = team.lead_user_id ? byId.get(team.lead_user_id) : undefined;
            const unit = unitName(team.bu_id);
            return (
              <li key={team.id} className="flex flex-col gap-4 rounded-lg border bg-surface p-4">
                <div className="flex items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium break-words">{team.name}</p>
                    {unit && (
                      <p className="mt-0.5 flex items-center gap-1 text-xs text-muted-foreground">
                        <Building2Icon className="size-3.5 shrink-0" aria-hidden />
                        <span className="min-w-0 break-words">{unit}</span>
                      </p>
                    )}
                  </div>
                  {team.can_manage && (
                    <RowMenu
                      name={team.name}
                      items={[
                        { label: c("edit"), onSelect: () => setEditing(team) },
                        { label: c("delete"), onSelect: () => remove(team), destructive: true },
                      ]}
                    />
                  )}
                </div>
                <div className="mt-auto flex items-center justify-between gap-3">
                  <p className="min-w-0 text-xs break-words text-muted-foreground">
                    {lead ? t("leadLabel", { name: nameOf(lead) }) : t("membersCount", { count: people.length })}
                  </p>
                  {people.length > 0 && (
                    <AvatarGroup aria-label={t("membersCount", { count: people.length })}>
                      {people.slice(0, 4).map((m) => (
                        <Avatar key={m.user_id} size="sm">
                          <AvatarFallback>{initials(nameOf(m))}</AvatarFallback>
                        </Avatar>
                      ))}
                      {people.length > 4 && <AvatarGroupCount>+{people.length - 4}</AvatarGroupCount>}
                    </AvatarGroup>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {canManage && editing && (
        <TeamSheet
          key={editing === "new" ? "new" : editing.id}
          team={editing === "new" ? undefined : editing}
          members={members.filter((m) => m.status !== "deactivated")}
          units={units}
          placeable={placeable.map((u) => u.id)}
          anyUnit={scope === "tenant"}
          onClose={() => setEditing(null)}
        />
      )}
    </section>
  );
}

function TeamSheet({
  team,
  members,
  units,
  placeable,
  anyUnit,
  onClose,
}: {
  team?: Team;
  members: Member[];
  units: Unit[];
  placeable: string[];
  anyUnit: boolean;
  onClose: () => void;
}) {
  const t = useTranslations("teams");
  const c = useTranslations("common");
  const f = useTranslations("form");
  const { run, pending } = useRun();
  const [name, setName] = useState(team?.name ?? "");
  // Without whole-workspace access a team must sit in a business unit in reach.
  const [buId, setBuId] = useState(team ? (team.bu_id ?? "") : anyUnit ? "" : (placeable[0] ?? ""));
  // Units it may move to, plus where it already is.
  const options = units.filter((u) => placeable.includes(u.id) || u.id === team?.bu_id);
  const [leadId, setLeadId] = useState(team?.lead_user_id ?? "");
  const [picked, setPicked] = useState<string[]>(team?.member_ids ?? []);
  const [query, setQuery] = useState("");
  const [error, setError] = useState<string>();

  const shown = members.filter((m) => nameOf(m).toLowerCase().includes(query.toLowerCase()) || m.email.toLowerCase().includes(query.toLowerCase()));
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError(f("required"));
    const body = { name: name.trim(), bu_id: buId || null, lead_user_id: leadId || null, member_ids: picked };
    const err = await run(() =>
      team ? api.PUT("/teams/{team_id}", { params: { path: { team_id: team.id } }, body }) : api.POST("/teams", { body }),
    );
    if (err) return setError(err);
    onClose();
  }

  return (
    <FormSheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={team ? t("editTitle") : t("addTitle")}
      description={t("body")}
      submitLabel={team ? c("save") : t("add")}
      pending={pending}
      onSubmit={submit}
    >
      <Field
        id="team-name"
        label={t("name")}
        placeholder={t("namePlaceholder")}
        maxLength={120}
        autoComplete="off"
        value={name}
        onChange={(e) => setName(e.target.value)}
        error={error}
      />
      <div className="grid gap-1.5">
        <Label htmlFor="team-bu">{t("bu")}</Label>
        <Select id="team-bu" value={buId} onChange={(e) => setBuId(e.target.value)}>
          {(anyUnit || (team && !team.bu_id)) && <option value="">{c("none")}</option>}
          {options.map((u) => (
            <option key={u.id} value={u.id}>
              {u.parent_id ? `— ${u.name}` : u.name}
            </option>
          ))}
        </Select>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="team-lead">{t("lead")}</Label>
        <Select id="team-lead" value={leadId} onChange={(e) => setLeadId(e.target.value)}>
          <option value="">{c("none")}</option>
          {members.map((m) => (
            <option key={m.user_id} value={m.user_id}>
              {nameOf(m)}
            </option>
          ))}
        </Select>
      </div>
      <fieldset className="grid gap-2">
        <legend className="mb-1.5 flex w-full items-center justify-between text-sm font-medium">
          {t("members")}
          <span className="text-xs font-normal text-muted-foreground">{t("membersCount", { count: picked.length })}</span>
        </legend>
        <div className="relative">
          <SearchIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-subtle-foreground" aria-hidden />
          <Input aria-label={t("searchMembers")} placeholder={t("searchMembers")} value={query} onChange={(e) => setQuery(e.target.value)} className="ps-9" />
        </div>
        <ul className="max-h-72 divide-y overflow-y-auto rounded-md border">
          {shown.map((m) => {
            const isLead = m.user_id === leadId;
            return (
              <li key={m.user_id}>
                <label className="flex min-h-11 cursor-pointer items-center gap-3 px-3 py-2 hover:bg-surface-subtle has-disabled:cursor-default">
                  <input
                    type="checkbox"
                    className="size-4 accent-primary"
                    checked={isLead || picked.includes(m.user_id)}
                    disabled={isLead}
                    onChange={() => toggle(m.user_id)}
                  />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm">{nameOf(m)}</span>
                    {m.full_name && <span className="block truncate text-xs text-muted-foreground">{m.email}</span>}
                  </span>
                  {isLead && <span className="text-xs text-muted-foreground">{t("lead")}</span>}
                </label>
              </li>
            );
          })}
        </ul>
      </fieldset>
    </FormSheet>
  );
}
