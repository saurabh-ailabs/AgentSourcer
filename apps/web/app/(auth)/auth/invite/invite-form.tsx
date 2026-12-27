"use client";

import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useTranslations } from "next-intl";
import { AuthHeading } from "@/components/auth-heading";
import { BadLink } from "@/components/bad-link";
import { Field, FormError, SubmitButton } from "@/components/form";
import { api, reloadTo } from "@/lib/api";

export function InviteForm({ token }: { token: string }) {
  const t = useTranslations("invite");
  const f = useTranslations("form");
  const [state, setState] = useState<"ready" | "bad" | "error">("ready");

  const schema = z.object({
    full_name: z.string().trim().min(1, f("required")).max(200),
    password: z.string().min(10, f("passwordShort")).max(128),
  });
  const { register, handleSubmit, formState } = useForm({
    resolver: zodResolver(schema),
    defaultValues: { full_name: "", password: "" },
  });
  const { errors, isSubmitting } = formState;

  async function onSubmit(values: z.infer<typeof schema>) {
    const { response } = await api.POST("/auth/invite/accept", { body: { token, ...values } });
    if (response.ok) return reloadTo("/");
    setState(response.status === 400 ? "bad" : "error");
  }

  if (state === "bad") return <BadLink />;
  return (
    <>
      <AuthHeading title={t("title")} body={t("body")} />
      <form onSubmit={handleSubmit(onSubmit)} noValidate className="grid gap-4">
        <FormError message={state === "error" ? f("genericError") : undefined} />
        <Field
          id="full_name"
          label={f("fullName")}
          autoComplete="name"
          error={errors.full_name?.message}
          {...register("full_name")}
        />
        <Field
          id="password"
          type="password"
          label={f("password")}
          hint={f("passwordHint")}
          autoComplete="new-password"
          error={errors.password?.message}
          {...register("password")}
        />
        <SubmitButton pending={isSubmitting}>{t("submit")}</SubmitButton>
      </form>
    </>
  );
}
