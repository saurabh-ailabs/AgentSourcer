import { cn } from "cn";
import type { Schemas } from "api-client";

export type StageColor = Schemas["StageIn"]["color"];
export const STAGE_COLORS: StageColor[] = ["slate", "indigo", "teal", "sky", "violet", "pink", "orange", "lime"];

// Full class names, so Tailwind finds them (DESIGN_SYSTEM §2.5 pairs, same in every theme).
export const STAGE_CLASSES: Record<StageColor, string> = {
  slate: "bg-stage-slate-soft text-stage-slate",
  indigo: "bg-stage-indigo-soft text-stage-indigo",
  teal: "bg-stage-teal-soft text-stage-teal",
  sky: "bg-stage-sky-soft text-stage-sky",
  violet: "bg-stage-violet-soft text-stage-violet",
  pink: "bg-stage-pink-soft text-stage-pink",
  orange: "bg-stage-orange-soft text-stage-orange",
  lime: "bg-stage-lime-soft text-stage-lime",
};

// A stage's colour always comes with its name, never colour alone.
export function StageChip({ name, color, className }: { name: string; color: StageColor; className?: string }) {
  return (
    <span className={cn("inline-flex max-w-full items-center rounded-sm px-1.5 py-0.5 text-xs font-medium", STAGE_CLASSES[color], className)}>
      <span className="truncate">{name}</span>
    </span>
  );
}
