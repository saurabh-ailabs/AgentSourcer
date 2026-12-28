"use client";

import { MailCheckIcon } from "lucide-react";
import { useTranslations } from "next-intl";
import { AuthHeading, AuthMark } from "@/components/auth-heading";
import { Button } from "@/components/ui/button";

export function CheckEmail({ message, onBack }: { message: string; onBack: () => void }) {
  const t = useTranslations("checkEmail");
  return (
    <div role="status">
      <AuthHeading
        title={t("title")}
        body={message}
        mark={
          <AuthMark>
            <MailCheckIcon />
          </AuthMark>
        }
      />
      <Button variant="secondary" size="lg" className="w-full" onClick={onBack}>
        {t("differentEmail")}
      </Button>
    </div>
  );
}
