import { UsersIcon } from "lucide-react";
import { useTranslations } from "next-intl";
import type { Schemas } from "api-client";

type Clash = Schemas["Clash"];

// Someone else is working this candidate in an open job (PRD §6.8). Icon + words, never colour alone.
export function ClashBadge({ clashes }: { clashes: Clash[] }) {
  const t = useTranslations("clash");
  if (!clashes.length) return null;
  return (
    <span className="inline-flex shrink-0 items-center gap-1 rounded-sm bg-warning-soft px-1.5 py-0.5 text-xs font-medium text-warning">
      <UsersIcon className="size-3" aria-hidden />
      {t("badge", { count: clashes.length })}
    </span>
  );
}

// The full line: "Active in 2 other jobs: Backend Engineer (Interview, owner Priya), …".
export function ClashNote({ clashes }: { clashes: Clash[] }) {
  const t = useTranslations("clash");
  if (!clashes.length) return null;
  const jobs = clashes.map((c) => t("job", { job: c.job_title, stage: c.stage_name, owner: c.owner_name })).join(", ");
  return (
    <p role="note" className="flex items-start gap-2 rounded-md border border-warning/30 bg-warning-soft px-3 py-2 text-sm">
      <UsersIcon className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
      <span className="break-words">{t("note", { count: clashes.length, jobs })}</span>
    </p>
  );
}
