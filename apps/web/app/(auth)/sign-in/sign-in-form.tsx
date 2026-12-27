"use client";

import { useState } from "react";
import Link from "next/link";
import { KeyRoundIcon, LockKeyholeIcon, MailIcon } from "lucide-react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useTranslations } from "next-intl";
import { AuthHeading } from "@/components/auth-heading";
import { CheckEmail } from "@/components/check-email";
import { Field, FormError, OrDivider, SubmitButton } from "@/components/form";
import { Button } from "@/components/ui/button";
import { api, reloadTo } from "@/lib/api";

type Mode = "password" | "link";

export function SignInForm() {
  const t = useTranslations("signIn");
  const f = useTranslations("form");
  const c = useTranslations("checkEmail");
  const [mode, setMode] = useState<Mode>("password");
  const [sentTo, setSentTo] = useState<string>();
  const [formError, setFormError] = useState<string>();

  const schema = z.object({
    email: z.email(f("emailInvalid")),
    password: mode === "password" ? z.string().min(1, f("required")) : z.string(),
  });
  const { register, handleSubmit, formState } = useForm({
    resolver: zodResolver(schema),
    defaultValues: { email: "", password: "" },
  });
  const { errors, isSubmitting } = formState;

  async function onSubmit({ email, password }: z.infer<typeof schema>) {
    setFormError(undefined);
    if (mode === "link") {
      const { response } = await api.POST("/auth/magic-link", { body: { email } });
      if (response.ok) return setSentTo(email);
      return setFormError(response.status === 429 ? f("tooMany") : f("genericError"));
    }
    const { response } = await api.POST("/auth/login", { body: { email, password } });
    if (response.ok) return reloadTo("/");
    setFormError(
      response.status === 401 ? t("wrongPassword") : response.status === 429 ? f("tooMany") : f("genericError"),
    );
  }

  if (sentTo) {
    return <CheckEmail message={c("link", { email: sentTo })} onBack={() => setSentTo(undefined)} />;
  }

  return (
    <>
      <AuthHeading title={t("title")} body={t("body")} />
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
          error={errors.email?.message}
          {...register("email")}
        />
        {mode === "password" && (
          <Field
            id="password"
            type="password"
            label={f("password")}
            placeholder={f("passwordPlaceholder")}
            icon={LockKeyholeIcon}
            autoComplete="current-password"
            error={errors.password?.message}
            aside={
              <Link
                href="/auth/reset"
                className="rounded-sm text-small font-medium text-primary-text underline-offset-4 hover:underline"
              >
                {t("forgot")}
              </Link>
            }
            {...register("password")}
          />
        )}
        <SubmitButton pending={isSubmitting}>{mode === "password" ? t("submit") : t("sendLink")}</SubmitButton>
        <OrDivider />
        <Button
          type="button"
          variant="secondary"
          size="lg"
          className="w-full"
          onClick={() => {
            setFormError(undefined);
            setMode(mode === "password" ? "link" : "password");
          }}
        >
          {mode === "password" ? <MailIcon aria-hidden /> : <KeyRoundIcon aria-hidden />}
          {mode === "password" ? t("useLink") : t("usePassword")}
        </Button>
      </form>
      <p className="mt-6 border-t pt-5 text-center text-small text-muted-foreground">{t("noAccount")}</p>
    </>
  );
}
