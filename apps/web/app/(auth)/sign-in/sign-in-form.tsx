"use client";

import { useState } from "react";
import Link from "next/link";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useTranslations } from "next-intl";
import { AuthHeading } from "@/components/auth-heading";
import { CheckEmail } from "@/components/check-email";
import { Field, FormError, SubmitButton } from "@/components/form";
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
      <AuthHeading title={t("title")} />
      <form onSubmit={handleSubmit(onSubmit)} noValidate className="grid gap-4">
        <FormError message={formError} />
        <Field
          id="email"
          type="email"
          label={f("email")}
          autoComplete="email"
          error={errors.email?.message}
          {...register("email")}
        />
        {mode === "password" && (
          <Field
            id="password"
            type="password"
            label={f("password")}
            autoComplete="current-password"
            error={errors.password?.message}
            aside={
              <Link href="/auth/reset" className="text-small font-medium text-primary-text hover:underline">
                {t("forgot")}
              </Link>
            }
            {...register("password")}
          />
        )}
        <SubmitButton pending={isSubmitting}>{mode === "password" ? t("submit") : t("sendLink")}</SubmitButton>
        <Button
          type="button"
          variant="ghost"
          size="lg"
          className="w-full"
          onClick={() => {
            setFormError(undefined);
            setMode(mode === "password" ? "link" : "password");
          }}
        >
          {mode === "password" ? t("useLink") : t("usePassword")}
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-muted-foreground">{t("noAccount")}</p>
    </>
  );
}
