"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { Loader2Icon, UserRoundIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { Field } from "@/components/form";
import { LocationFields, type Location } from "@/components/location-fields";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { memberId } from "@/lib/utils";
import { useRun } from "@/lib/use-run";

export function ProfileForm({ user, profile }: { user: Schemas["User"]; profile: Schemas["Profile"] }) {
  const t = useTranslations("profile");
  const p = useTranslations("people");
  const c = useTranslations("common");
  const f = useTranslations("form");
  const { run, pending } = useRun();
  const [name, setName] = useState(user.full_name);
  const [location, setLocation] = useState<Location>({ place: profile.place, timezone: profile.timezone });
  const [error, setError] = useState<string>();

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError(f("required"));
    const err = await run(() =>
      api.PATCH("/me/profile", {
        body: { full_name: name.trim(), place_id: location.place?.id ?? null, timezone: location.timezone },
      }),
    );
    setError(err ?? undefined);
    if (!err) toast.success(c("saved"));
  }

  return (
    <form onSubmit={submit} noValidate className="grid max-w-lg gap-6">
      <div>
        <h2 className="text-base font-semibold">{t("title")}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("body")}</p>
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 rounded-lg border bg-surface p-4 text-sm">
        <dt className="text-muted-foreground">{t("id")}</dt>
        <dd className="font-mono">{memberId(profile.number)}</dd>
        <dt className="text-muted-foreground">{t("email")}</dt>
        <dd className="min-w-0 break-words">{user.email}</dd>
      </dl>
      <Field
        id="profile-name"
        label={p("name")}
        icon={UserRoundIcon}
        autoComplete="name"
        maxLength={200}
        value={name}
        onChange={(e) => setName(e.target.value)}
        error={error}
      />
      <LocationFields value={location} onChange={setLocation} />
      <div>
        <Button type="submit" disabled={pending}>
          {pending && <Loader2Icon className="animate-spin" aria-hidden />}
          {t("save")}
        </Button>
      </div>
    </form>
  );
}
