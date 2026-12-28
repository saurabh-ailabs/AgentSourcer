"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { BanIcon, MailIcon, UserPlusIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { Field } from "@/components/form";
import { FormSheet } from "@/components/form-sheet";
import { StatusBadge } from "@/components/status-badge";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import { initials } from "@/lib/utils";
import { useRun } from "../use-run";

type Member = Schemas["Member"];
type Role = Schemas["Role"];

export function PeopleList({
  members,
  roles,
  meId,
  canManage,
}: {
  members: Member[];
  roles: Role[];
  meId: string;
  canManage: boolean;
}) {
  const t = useTranslations("people");
  const c = useTranslations("common");
  const { run } = useRun();
  const [inviting, setInviting] = useState(false);

  async function setActive(m: Member, active: boolean) {
    const err = await run(() => api.PATCH("/members/{user_id}", { params: { path: { user_id: m.user_id } }, body: { active } }));
    return err;
  }

  async function deactivate(m: Member) {
    const err = await setActive(m, false);
    if (err) return toast.error(err);
    const name = m.full_name || m.email;
    toast(t("deactivatedToast", { name }), {
      duration: 10_000,
      action: { label: c("undo"), onClick: () => void setActive(m, true).then((e) => e && toast.error(e)) },
    });
  }

  async function reactivate(m: Member) {
    const err = await setActive(m, true);
    if (err) toast.error(err);
    else toast.success(t("reactivatedToast", { name: m.full_name || m.email }));
  }

  async function changeRole(m: Member, role_id: string) {
    const err = await run(() => api.PATCH("/members/{user_id}", { params: { path: { user_id: m.user_id } }, body: { role_id } }));
    if (err) toast.error(err);
    else toast.success(t("roleChanged"));
  }

  return (
    <section className="grid gap-4">
      <div className="flex items-center justify-between gap-4">
        <p className="text-sm text-muted-foreground">{t("count", { count: members.length })}</p>
        {canManage && (
          <Button onClick={() => setInviting(true)}>
            <UserPlusIcon aria-hidden />
            {t("invite")}
          </Button>
        )}
      </div>

      <ul className="divide-y rounded-lg border bg-surface">
        {members.map((m) => {
          const self = m.user_id === meId;
          const editable = canManage && !self;
          const name = m.full_name || m.email;
          const off = m.status === "deactivated";
          return (
            <li key={m.user_id} className="flex flex-col gap-3 p-4 md:flex-row md:items-center">
              <div className="flex min-w-0 flex-1 items-center gap-3">
                <Avatar className={off ? "opacity-50" : undefined}>
                  <AvatarFallback>{m.full_name ? initials(m.full_name) : <MailIcon className="size-4" aria-hidden />}</AvatarFallback>
                </Avatar>
                <div className="min-w-0">
                  <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-medium">
                    <span className="truncate">{name}</span>
                    {self && <span className="text-xs font-normal text-muted-foreground">({c("you")})</span>}
                    {m.status === "invited" && <StatusBadge icon={MailIcon} label={t("invited")} tone="info" />}
                    {off && <StatusBadge icon={BanIcon} label={t("deactivated")} tone="muted" />}
                  </p>
                  {m.full_name && <p className="truncate text-sm text-muted-foreground">{m.email}</p>}
                </div>
              </div>

              <div className="flex items-center gap-2 ps-13 md:ps-0">
                {editable && !off ? (
                  <Select
                    aria-label={t("changeRole")}
                    value={m.role_id}
                    onChange={(e) => void changeRole(m, e.target.value)}
                    className="w-44"
                  >
                    {roles.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name}
                      </option>
                    ))}
                  </Select>
                ) : (
                  <span className="w-44 text-sm text-muted-foreground">{m.role_name}</span>
                )}
                {editable &&
                  (off ? (
                    <Button variant="secondary" size="sm" onClick={() => void reactivate(m)}>
                      {t("reactivate")}
                    </Button>
                  ) : (
                    <Button variant="ghost" size="sm" onClick={() => void deactivate(m)}>
                      {t("deactivate")}
                    </Button>
                  ))}
              </div>
            </li>
          );
        })}
      </ul>

      {canManage && <InviteSheet open={inviting} onOpenChange={setInviting} roles={roles} />}
    </section>
  );
}

function InviteSheet({ open, onOpenChange, roles }: { open: boolean; onOpenChange: (o: boolean) => void; roles: Role[] }) {
  const t = useTranslations("people");
  const f = useTranslations("form");
  const { run, pending } = useRun();
  const defaultRole = roles.find((r) => r.system_key === "recruiter")?.id ?? roles[0]?.id ?? "";
  const [email, setEmail] = useState("");
  const [roleId, setRoleId] = useState(defaultRole);
  const [error, setError] = useState<string>();

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return setError(f("emailInvalid"));
    const err = await run(() => api.POST("/invites", { body: { email, role_id: roleId } }));
    if (err) return setError(err);
    toast.success(t("sent", { email }));
    setEmail("");
    setError(undefined);
    onOpenChange(false);
  }

  return (
    <FormSheet
      open={open}
      onOpenChange={onOpenChange}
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
      <div className="grid gap-1.5">
        <Label htmlFor="invite-role">{t("role")}</Label>
        <Select id="invite-role" value={roleId} onChange={(e) => setRoleId(e.target.value)}>
          {roles.map((r) => (
            <option key={r.id} value={r.id}>
              {r.name}
            </option>
          ))}
        </Select>
      </div>
    </FormSheet>
  );
}
