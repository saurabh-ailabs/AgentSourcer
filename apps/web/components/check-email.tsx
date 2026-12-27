"use client";

import { MailCheckIcon } from "lucide-react";
import { useTranslations } from "next-intl";
import { Button } from "@/components/ui/button";

export function CheckEmail({ message, onBack }: { message: string; onBack: () => void }) {
  const t = useTranslations("checkEmail");
  return (
    <div className="grid gap-4" role="status">
      <MailCheckIcon className="size-6 text-primary-text" aria-hidden />
      <h1 className="text-xl font-semibold">{t("title")}</h1>
      <p className="text-sm text-muted-foreground">{message}</p>
      <Button variant="secondary" size="lg" className="w-full" onClick={onBack}>
        {t("differentEmail")}
      </Button>
    </div>
  );
}
