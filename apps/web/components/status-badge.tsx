import { cn } from "cn";
import type { LucideIcon } from "lucide-react";

// Status is never colour alone (DESIGN_SYSTEM §2.3): icon + text, caption size.
export function StatusBadge({ icon: Icon, label, tone }: { icon: LucideIcon; label: string; tone: "info" | "muted" }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-sm px-1.5 py-0.5 text-xs font-medium whitespace-nowrap",
        tone === "info" ? "bg-info-soft text-info" : "bg-surface-subtle text-muted-foreground",
      )}
    >
      <Icon className="size-3.5" aria-hidden />
      {label}
    </span>
  );
}
