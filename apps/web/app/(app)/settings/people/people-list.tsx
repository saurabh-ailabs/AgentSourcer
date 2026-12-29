"use client";

import { useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { BanIcon, MailIcon, MapPinIcon, ShieldIcon, UserPlusIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { Field } from "@/components/form";
import { FormSheet } from "@/components/form-sheet";
import { LocationFields, localTime, placeLabel, type Location } from "@/components/location-fields";
import { StatusBadge } from "@/components/status-badge";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { NoMatch, SearchField, matchesSearch } from "@/components/list-view";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import { initials, memberId } from "@/lib/utils";
import { RowMenu } from "@/components/row-menu";
import { useRun } from "@/lib/use-run";

type Member = Schemas["Member"];
type Role = Schemas["Role"];
type Unit = Schemas["BusinessUnit"];

export function PeopleList({
  members,
  roles,
  units,
  meId,
  canManage,
}: {
  members: Member[];
  roles: Role[];
  units: Unit[];
  meId: string;
  canManage: boolean;
}) {
  const t = useTranslations("people");
  const c = useTranslations("common");
  const l = useTranslations("location");
  const locale = useLocale();
  const { run } = useRun();
  const [inviting, setInviting] = useState(false);
  const [editing, setEditing] = useState<Member | null>(null);
  const [search, setSearch] = useState("");
  const shown = members.filter((m) => matchesSearch(`${m.full_name} ${m.email} ${memberId(m.number)}`, search));

  const setActive = (m: Member, active: boolean) =>
    run(() => api.PATCH("/members/{user_id}", { params: { path: { user_id: m.user_id } }, body: { active } }));

  async function deactivate(m: Member) {
    const err = await setActive(m, false);
    if (err) return toast.error(err);
    toast(t("deactivatedToast", { name: m.full_name || m.email }), {
      duration: 10_000,
      action: { label: c("undo"), onClick: () => void setActive(m, true).then((e) => e && toast.error(e)) },
    });
  }

  async function reactivate(m: Member) {
    const err = await setActive(m, true);
    if (err) toast.error(err);
    else toast.success(t("reactivatedToast", { name: m.full_name || m.email }));
  }

  return (
    <section className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">{t("count", { count: members.length })}</p>
        <div className="flex w-full flex-wrap items-center gap-3 sm:w-auto">
          <SearchField label={t("search")} value={search} onChange={setSearch} className="min-w-0 flex-1 sm:w-64 sm:flex-none" />
          {canManage && (
            <Button onClick={() => setInviting(true)}>
              <UserPlusIcon aria-hidden />
              {t("invite")}
            </Button>
          )}
        </div>
      </div>

      {shown.length === 0 && <NoMatch>{c("noMatch")}</NoMatch>}
      <ul className="divide-y rounded-lg border bg-surface empty:hidden">
        {shown.map((m) => {
          const self = m.user_id === meId;
          const off = m.status === "deactivated";
          const name = m.full_name || m.email;
          return (
            <li key={m.user_id} className="flex items-start gap-3 p-4 md:items-center">
              <Avatar className={off ? "opacity-50" : undefined}>
                <AvatarFallback>{m.full_name ? initials(m.full_name) : <MailIcon className="size-4" aria-hidden />}</AvatarFallback>
              </Avatar>
              <div className="grid min-w-0 flex-1 gap-1 md:grid-cols-[minmax(0,1fr)_10rem_13rem] md:items-center md:gap-4">
                <div className="min-w-0">
                  <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-medium">
                    <span className="break-words">{name}</span>
                    {self && <span className="text-xs font-normal text-muted-foreground">({c("you")})</span>}
                    {m.via_platform && <StatusBadge icon={ShieldIcon} label={t("platformAdmin")} tone="info" />}
                    {m.status === "invited" && <StatusBadge icon={MailIcon} label={t("invited")} tone="info" />}
                    {off && <StatusBadge icon={BanIcon} label={t("deactivated")} tone="muted" />}
                  </p>
                  <p className="text-sm break-words text-muted-foreground">
                    <span className="font-mono text-xs">{memberId(m.number)}</span>
                    {m.full_name && <> · {m.email}</>}
                  </p>
                </div>
                <p className="text-sm break-words text-muted-foreground">
                  {m.role_name}
                  {m.bu_id && <> · {units.find((u) => u.id === m.bu_id)?.name}</>}
                </p>
                <p className="flex min-w-0 items-start gap-1.5 text-sm text-muted-foreground">
                  {(m.place || m.timezone) && <MapPinIcon className="mt-0.5 size-3.5 shrink-0" aria-hidden />}
                  <span className="min-w-0 break-words">
                    {m.place && placeLabel(m.place, locale)}
                    {m.place && m.timezone && " · "}
                    {m.timezone && <span suppressHydrationWarning>{l("localTime", { time: localTime(m.timezone, locale) })}</span>}
                  </span>
                </p>
              </div>
              {self ? (
                <Button variant="ghost" size="sm" asChild>
                  <Link href="/settings/profile">{t("yourProfile")}</Link>
                </Button>
              ) : (
                canManage && !m.via_platform && (
                  <RowMenu
                    name={name}
                    items={[
                      { label: t("edit"), onSelect: () => setEditing(m) },
                      off
                        ? { label: t("reactivate"), onSelect: () => void reactivate(m) }
                        : { label: t("deactivate"), onSelect: () => void deactivate(m), destructive: true },
                    ]}
                  />
                )
              )}
            </li>
          );
        })}
      </ul>

      {canManage && inviting && <InviteSheet roles={roles} units={units} onClose={() => setInviting(false)} />}
      {canManage && editing && (
        <EditSheet key={editing.user_id} member={editing} roles={roles} units={units} onClose={() => setEditing(null)} />
      )}
    </section>
  );
}

function RoleSelect({ roles, value, onChange }: { roles: Role[]; value: string; onChange: (id: string) => void }) {
  const t = useTranslations("people");
  return (
    <div className="grid gap-1.5">
      <Label htmlFor="person-role">{t("role")}</Label>
      <Select id="person-role" value={value} onChange={(e) => onChange(e.target.value)}>
        {roles.map((r) => (
          <option key={r.id} value={r.id}>
            {r.name}
          </option>
        ))}
      </Select>
    </div>
  );
}

function UnitSelect({ units, value, onChange }: { units: Unit[]; value: string; onChange: (id: string) => void }) {
  const t = useTranslations("people");
  return (
    <div className="grid gap-1.5">
      <Label htmlFor="person-bu">{t("bu")}</Label>
      <Select id="person-bu" value={value} onChange={(e) => onChange(e.target.value)} aria-describedby="person-bu-hint">
        <option value="">{t("buNone")}</option>
        {units.map((u) => (
          <option key={u.id} value={u.id}>
            {u.parent_id ? `— ${u.name}` : u.name}
          </option>
        ))}
      </Select>
      <p id="person-bu-hint" className="text-xs text-muted-foreground">
        {t("buHint")}
      </p>
    </div>
  );
}

// Top-level units, each followed by its sub-units, so the picker reads as a tree.
function ordered(units: Unit[]) {
  return units.filter((u) => !u.parent_id).flatMap((top) => [top, ...units.filter((u) => u.parent_id === top.id)]);
}

function InviteSheet({ roles, units, onClose }: { roles: Role[]; units: Unit[]; onClose: () => void }) {
  const t = useTranslations("people");
  const f = useTranslations("form");
  const { run, pending } = useRun();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [roleId, setRoleId] = useState(roles.find((r) => r.system_key === "recruiter")?.id ?? roles[0]?.id ?? "");
  const [location, setLocation] = useState<Location>({ place: null, timezone: null });
  const [buId, setBuId] = useState("");
  const [error, setError] = useState<string>();

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return setError(f("emailInvalid"));
    const err = await run(() =>
      api.POST("/invites", {
        body: {
          email,
          role_id: roleId,
          full_name: name.trim() || null,
          place_id: location.place?.id ?? null,
          timezone: location.timezone,
          bu_id: buId || null,
        },
      }),
    );
    if (err) return setError(err);
    toast.success(t("sent", { email }));
    onClose();
  }

  return (
    <FormSheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={t("inviteTitle")}
      description={t("inviteBody")}
      submitLabel={t("send")}
      pending={pending}
      onSubmit={submit}
    >
      <Field
        id="invite-email"
        type="email"
        label={t("email")}
        placeholder={t("emailPlaceholder")}
        icon={MailIcon}
        autoComplete="off"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        error={error}
      />
      <Field
        id="invite-name"
        label={t("name")}
        placeholder={t("namePlaceholder")}
        hint={t("nameHint")}
        autoComplete="off"
        maxLength={200}
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <RoleSelect roles={roles} value={roleId} onChange={setRoleId} />
      <UnitSelect units={ordered(units)} value={buId} onChange={setBuId} />
      <LocationFields value={location} onChange={setLocation} />
    </FormSheet>
  );
}

function EditSheet({ member, roles, units, onClose }: { member: Member; roles: Role[]; units: Unit[]; onClose: () => void }) {
  const t = useTranslations("people");
  const c = useTranslations("common");
  const f = useTranslations("form");
  const { run, pending } = useRun();
  // An admin may set the name only until the person joins; after that it's theirs.
  const nameEditable = member.status === "invited";
  const [name, setName] = useState(member.full_name);
  const [roleId, setRoleId] = useState(member.role_id);
  const [location, setLocation] = useState<Location>({ place: member.place, timezone: member.timezone });
  const [buId, setBuId] = useState(member.bu_id ?? "");
  const [error, setError] = useState<string>();

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (nameEditable && !name.trim()) return setError(f("required"));
    const err = await run(() =>
      api.PATCH("/members/{user_id}", {
        params: { path: { user_id: member.user_id } },
        body: {
          ...(nameEditable && name.trim() !== member.full_name ? { full_name: name.trim() } : {}),
          ...(roleId !== member.role_id ? { role_id: roleId } : {}),
          place_id: location.place?.id ?? null,
          timezone: location.timezone,
          bu_id: buId || null,
        },
      }),
    );
    if (err) return setError(err);
    toast.success(t("updated"));
    onClose();
  }

  return (
    <FormSheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={t("editTitle")}
      description={`${memberId(member.number)} · ${member.email}`}
      submitLabel={c("save")}
      pending={pending}
      onSubmit={submit}
    >
      <Field
        id="person-name"
        label={t("name")}
        hint={nameEditable ? undefined : t("nameLocked")}
        disabled={!nameEditable}
        maxLength={200}
        value={name}
        onChange={(e) => setName(e.target.value)}
        error={error}
      />
      <RoleSelect roles={roles} value={roleId} onChange={setRoleId} />
      <UnitSelect units={ordered(units)} value={buId} onChange={setBuId} />
      <LocationFields value={location} onChange={setLocation} />
    </FormSheet>
  );
}
