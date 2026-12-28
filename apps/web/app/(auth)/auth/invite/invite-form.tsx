"use client";

import { useState } from "react";
import { LockKeyholeIcon, MailIcon, UserRoundIcon } from "lucide-react";
import { useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useTranslations } from "next-intl";
import { AuthHeading } from "@/components/auth-heading";
import { BadLink } from "@/components/bad-link";
import { Field, FormError, SubmitButton } from "@/components/form";
import type { Schemas } from "api-client";
import { api, reloadTo } from "@/lib/api";
import { initials } from "@/lib/utils";
import type { InviteDetails } from "@/lib/session";

export function InviteForm({ token, invite }: { token: string; invite: InviteDetails }) {
  const t = useTranslations("invite");
  const f = useTranslations("form");
  const [state, setState] = useState<"ready" | "bad" | "error">("ready");

  // Someone who already has an account accepts in one click: no name or password to set.
  const existing = invite.has_account;
  const schema = z.object({
    full_name: existing ? z.string() : z.string().trim().min(1, f("required")).max(200),
    password: existing ? z.string() : z.string().min(10, f("passwordShort")).max(128),
  });
  const { register, handleSubmit, formState, control } = useForm({
    resolver: zodResolver(schema),
    defaultValues: { full_name: invite.full_name, password: "" },
  });
  const password = useWatch({ control, name: "password" });
  const { errors, isSubmitting } = formState;

  async function onSubmit(values: z.infer<typeof schema>) {
    const body: Schemas["AcceptInvite"] = existing ? { token } : { token, ...values };
    const { response } = await api.POST("/auth/invite/accept", { body });
    if (response.ok) return reloadTo("/");
    setState(response.status === 400 ? "bad" : "error");
  }

  if (state === "bad") return <BadLink />;
  return (
    <>
      <AuthHeading
        eyebrow={t("eyebrow")}
        title={invite.workspace_name}
        body={existing ? t("existingBody") : t("body")}
        mark={
          <span className="flex size-12 items-center justify-center rounded-lg bg-primary text-base font-semibold text-primary-foreground shadow-1" aria-hidden>
            {initials(invite.workspace_name)}
          </span>
        }
      >
        <p className="mt-1 inline-flex max-w-full items-center gap-1.5 rounded-xl border bg-surface-subtle px-3 py-1 text-small text-muted-foreground">
          <MailIcon className="size-3.5 shrink-0" aria-hidden />
          <span className="wrap-break-word">{t("sentTo", { email: invite.email })}</span>
        </p>
      </AuthHeading>
      <form onSubmit={handleSubmit(onSubmit)} noValidate className="grid gap-5">
        <FormError message={state === "error" ? f("genericError") : undefined} />
        {!existing && (
          <>
            <Field
              id="full_name"
              label={f("fullName")}
              placeholder={f("fullNamePlaceholder")}
              icon={UserRoundIcon}
              autoComplete="name"
              autoFocus
              error={errors.full_name?.message}
              {...register("full_name")}
            />
            <Field
              id="password"
              type="password"
              label={f("password")}
              placeholder={f("newPasswordPlaceholder")}
              icon={LockKeyholeIcon}
              check={{ label: f("passwordRule"), met: password.length >= 10 }}
              autoComplete="new-password"
              error={errors.password?.message}
              {...register("password")}
            />
          </>
        )}
        <SubmitButton pending={isSubmitting}>{existing ? t("accept") : t("submit")}</SubmitButton>
      </form>
    </>
  );
}
