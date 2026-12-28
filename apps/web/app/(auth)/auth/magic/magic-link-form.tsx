"use client";

import { useState } from "react";
import { LogInIcon } from "lucide-react";
import { useTranslations } from "next-intl";
import { AuthHeading, AuthMark } from "@/components/auth-heading";
import { BadLink } from "@/components/bad-link";
import { FormError, SubmitButton } from "@/components/form";
import { api, reloadTo } from "@/lib/api";

// A button, not an automatic sign-in: email link scanners that open the page must not use up the link.
export function MagicLinkForm({ token }: { token: string }) {
  const t = useTranslations("magic");
  const f = useTranslations("form");
  const [pending, setPending] = useState(false);
  const [state, setState] = useState<"ready" | "bad" | "error">("ready");

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setPending(true);
    const { response } = await api.POST("/auth/magic-link/verify", { body: { token } });
    if (response.ok) return reloadTo("/");
    setPending(false);
    setState(response.status === 400 ? "bad" : "error");
  }

  if (state === "bad") return <BadLink />;
  return (
    <form onSubmit={onSubmit} className="grid gap-4">
      <AuthHeading title={t("title")} body={t("body")} mark={<AuthMark><LogInIcon /></AuthMark>} />
      <FormError message={state === "error" ? f("genericError") : undefined} />
      <SubmitButton pending={pending}>{t("submit")}</SubmitButton>
    </form>
  );
}
