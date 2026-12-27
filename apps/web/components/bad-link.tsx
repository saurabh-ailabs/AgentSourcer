import Link from "next/link";
import { useTranslations } from "next-intl";
import { AuthHeading } from "@/components/auth-heading";
import { Button } from "@/components/ui/button";

export function BadLink() {
  const t = useTranslations("badLink");
  return (
    <>
      <AuthHeading title={t("title")} body={t("body")} />
      <Button asChild variant="secondary" size="lg" className="w-full">
        <Link href="/sign-in">{t("back")}</Link>
      </Button>
    </>
  );
}
