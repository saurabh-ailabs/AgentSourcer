"use client";

import { useTranslations } from "next-intl";
import { CheckIcon, CircleDashedIcon, CircleHelpIcon, LoaderIcon, SparklesIcon, XIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { cn } from "cn";

type Score = Schemas["JobScore"];
type Coverage = Schemas["CoverageItem"];

// Must-have coverage: icon + word + colour, never colour alone (DESIGN_SYSTEM status rules).
const COVERAGE = {
  present: { icon: CheckIcon, className: "border-success text-success" },
  partial: { icon: CircleDashedIcon, className: "border-warning text-warning" },
  missing: { icon: XIcon, className: "border-danger text-danger" },
  unverified: { icon: CircleHelpIcon, className: "border-border text-muted-foreground" },
} as const;

export function CoverageChips({ coverage, label }: { coverage: Coverage[]; label: string }) {
  const t = useTranslations("sourcing");
  if (!coverage.length) return null;
  return (
    <ul aria-label={label} className="flex flex-wrap gap-1.5">
      {coverage.map((c) => {
        const { icon: Icon, className } = COVERAGE[c.status];
        return (
          <li key={c.skill} title={c.evidence ?? undefined} className={cn("inline-flex items-center gap-1 rounded-md border bg-surface px-2 py-0.5 text-sm", className)}>
            <Icon className="size-3.5 shrink-0" aria-hidden />
            <span className="text-foreground">{c.skill}</span>
            <span className="text-xs">{t(`status.${c.status}`)}</span>
          </li>
        );
      })}
    </ul>
  );
}

// A pipeline member's fit for the job: the score and how many must-haves are found.
export function MatchScore({ match, className }: { match: Score | null | undefined; className?: string }) {
  const t = useTranslations("candidates.match");
  if (!match) return <span className={cn("text-sm text-subtle-foreground", className)}>{t("none")}</span>;
  const total = match.coverage.length;
  const have = match.coverage.filter((c) => c.status === "present").length;
  return (
    <span className={cn("inline-flex flex-wrap items-baseline gap-x-1.5", className)} title={match.ai ? t("fromAi") : match.from_sourcing ? t("fromSourcing") : t("fromRules")}>
      {match.ai && <SparklesIcon className="size-3.5 self-center text-ai" aria-label={t("aiMark")} />}
      <span className="text-base font-semibold tabular-nums" aria-label={t("aria", { score: match.score })}>
        {match.score}
      </span>
      {total > 0 && <span className="text-xs text-muted-foreground">{t("must", { have, total })}</span>}
      {match.explaining && (
        <span className="inline-flex items-center gap-1 text-xs text-ai">
          <LoaderIcon className="size-3 animate-spin motion-reduce:animate-none" aria-hidden />
          {t("explaining")}
        </span>
      )}
    </span>
  );
}
