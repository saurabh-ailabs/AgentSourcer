import { getTranslations } from "next-intl/server";

// Placeholder logo until the name is final (DESIGN_SYSTEM §6): text wordmark + gradient dot.
export async function Wordmark() {
  const t = await getTranslations("app");
  return (
    <span className="inline-flex items-center gap-2 text-base font-semibold">
      <span className="size-2.5 rounded-full bg-(image:--ai-gradient)" aria-hidden />
      {t("name")}
    </span>
  );
}
