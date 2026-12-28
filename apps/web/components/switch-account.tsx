"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowRightLeftIcon, Loader2Icon } from "lucide-react";
import { useTranslations } from "next-intl";
import { AuthHeading, AuthMark } from "@/components/auth-heading";
import { Button } from "@/components/ui/button";
import { signOut } from "@/lib/api";

// Shown when someone is signed in and opens a link meant for a different email. Nothing changes
// until they choose: sign out and reopen this same link, or keep their session.
export function SwitchAccount({
  kind,
  current,
  target,
}: {
  kind: "invite" | "magic" | "reset";
  current: string;
  target: string;
}) {
  const t = useTranslations("switchAccount");
  const [pending, setPending] = useState(false);

  return (
    <>
      <AuthHeading
        title={t("title")}
        body={t.rich(kind, {
          current,
          target,
          b: (chunks) => <span className="font-medium wrap-break-word text-foreground">{chunks}</span>,
        })}
        mark={
          <AuthMark>
            <ArrowRightLeftIcon />
          </AuthMark>
        }
      />
      <div className="grid gap-3">
        <Button
          size="lg"
          className="w-full"
          disabled={pending}
          onClick={() => {
            setPending(true);
            void signOut(window.location.pathname + window.location.search);
          }}
        >
          {pending && <Loader2Icon className="animate-spin" aria-hidden />}
          {t("continue")}
        </Button>
        <Button asChild variant="secondary" size="lg" className="w-full">
          <Link href="/">{t("stay")}</Link>
        </Button>
      </div>
      <p className="mt-5 text-center text-small text-muted-foreground">{t("note")}</p>
    </>
  );
}
