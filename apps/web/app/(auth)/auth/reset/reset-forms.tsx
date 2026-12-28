"use client";

import { useState } from "react";
import Link from "next/link";
import { KeyRoundIcon, LockKeyholeIcon, MailIcon } from "lucide-react";
import { useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useTranslations } from "next-intl";
import { AuthHeading, AuthMark } from "@/components/auth-heading";
import { BadLink } from "@/components/bad-link";
import { CheckEmail } from "@/components/check-email";
import { Field, FormError, SubmitButton } from "@/components/form";
import { api, reloadTo } from "@/lib/api";

export function ResetRequestForm() {
  const t = useTranslations("reset");
  const f = useTranslations("form");
  const c = useTranslations("checkEmail");
  const [sentTo, setSentTo] = useState<string>();
  const [formError, setFormError] = useState<string>();

  const schema = z.object({ email: z.email(f("emailInvalid")) });
  const { register, handleSubmit, formState } = useForm({
    resolver: zodResolver(schema),
    defaultValues: { email: "" },
  });

  async function onSubmit({ email }: z.infer<typeof schema>) {
    setFormError(undefined);
    const { response } = await api.POST("/auth/password-reset", { body: { email } });
    if (response.ok) return setSentTo(email);
    setFormError(response.status === 429 ? f("tooMany") : f("genericError"));
  }

  if (sentTo) return <CheckEmail message={c("reset", { email: sentTo })} onBack={() => setSentTo(undefined)} />;
  return (
    <>
      <AuthHeading title={t("requestTitle")} body={t("requestBody")} mark={<AuthMark><KeyRoundIcon /></AuthMark>} />
      <form onSubmit={handleSubmit(onSubmit)} noValidate className="grid gap-5">
        <FormError message={formError} />
        <Field
          id="email"
          type="email"
          label={f("email")}
          placeholder={f("emailPlaceholder")}
          icon={MailIcon}
          autoComplete="email"
          autoFocus
          error={formState.errors.email?.message}
          {...register("email")}
        />
        <SubmitButton pending={formState.isSubmitting}>{t("requestSubmit")}</SubmitButton>
      </form>
      <p className="mt-6 border-t pt-5 text-center text-small">
        <Link href="/sign-in" className="font-medium text-primary-text hover:underline">
          {t("back")}
        </Link>
      </p>
    </>
  );
}

export function ResetConfirmForm({ token }: { token: string }) {
  const t = useTranslations("reset");
  const f = useTranslations("form");
  const [state, setState] = useState<"ready" | "bad" | "error">("ready");

  const schema = z.object({ password: z.string().min(10, f("passwordShort")).max(128) });
  const { register, handleSubmit, formState, control } = useForm({
    resolver: zodResolver(schema),
    defaultValues: { password: "" },
  });
  const password = useWatch({ control, name: "password" });

  async function onSubmit({ password }: z.infer<typeof schema>) {
    const { response } = await api.POST("/auth/password-reset/confirm", { body: { token, password } });
    if (response.ok) return reloadTo("/");
    setState(response.status === 400 ? "bad" : "error");
  }

  if (state === "bad") return <BadLink />;
  return (
    <>
      <AuthHeading title={t("title")} body={t("body")} mark={<AuthMark><LockKeyholeIcon /></AuthMark>} />
      <form onSubmit={handleSubmit(onSubmit)} noValidate className="grid gap-5">
        <FormError message={state === "error" ? f("genericError") : undefined} />
        <Field
          id="password"
          type="password"
          label={f("newPassword")}
          placeholder={f("newPasswordPlaceholder")}
          icon={LockKeyholeIcon}
          check={{ label: f("passwordRule"), met: password.length >= 10 }}
          autoFocus
          autoComplete="new-password"
          error={formState.errors.password?.message}
          {...register("password")}
        />
        <SubmitButton pending={formState.isSubmitting}>{t("submit")}</SubmitButton>
      </form>
    </>
  );
}
