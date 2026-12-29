"use client";

import { useState } from "react";
import { CircleAlertIcon, CircleCheckIcon, CircleIcon, EyeIcon, EyeOffIcon, Loader2Icon, type LucideIcon } from "lucide-react";
import { useTranslations } from "next-intl";
import { cn } from "cn";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

type Check = { label: string; met: boolean };

// Label above, example as placeholder, hint or live check below, error under the field linked by
// aria-describedby (DESIGN_SYSTEM §8.4, §9). Password fields get a show/hide toggle.
export function Field({
  id,
  label,
  hint,
  warn,
  check,
  error,
  aside,
  icon: Icon,
  type = "text",
  ...input
}: React.ComponentProps<"input"> & {
  id: string;
  label: string;
  hint?: string;
  warn?: string; // "check this" (e.g. a value parsing wasn't sure of): warning colour + icon
  check?: Check;
  error?: string;
  aside?: React.ReactNode;
  icon?: LucideIcon;
}) {
  const t = useTranslations("form");
  const [visible, setVisible] = useState(false);
  const isPassword = type === "password";
  const below = error ? "error" : warn ? "warn" : check ? "check" : hint ? "hint" : undefined;

  return (
    <div className="grid gap-1.5">
      <div className="flex items-center justify-between gap-2">
        <Label htmlFor={id}>{label}</Label>
        {aside}
      </div>
      <div className="group relative">
        {Icon && (
          <Icon
            className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-subtle-foreground transition-colors duration-(--duration-fast) group-focus-within:text-primary-text"
            aria-hidden
          />
        )}
        <Input
          id={id}
          type={isPassword && visible ? "text" : type}
          aria-invalid={!!error}
          aria-describedby={below && `${id}-${below}`}
          className={cn(Icon && "ps-9", isPassword && "pe-11", warn && !error && "border-warning")}
          {...input}
        />
        {isPassword && (
          <button
            type="button"
            onClick={() => setVisible(!visible)}
            aria-label={visible ? t("hidePassword") : t("showPassword")}
            aria-pressed={visible}
            className="absolute inset-y-0 right-0 flex w-10 items-center justify-center rounded-e-md text-subtle-foreground transition-colors duration-(--duration-fast) hover:text-foreground pointer-coarse:w-11"
          >
            {visible ? <EyeOffIcon className="size-4" aria-hidden /> : <EyeIcon className="size-4" aria-hidden />}
          </button>
        )}
      </div>
      {below === "error" && (
        <p id={`${id}-error`} className="flex items-center gap-1.5 text-small text-danger">
          <CircleAlertIcon className="size-4 shrink-0" aria-hidden />
          {error}
        </p>
      )}
      {below === "warn" && (
        <p id={`${id}-warn`} className="flex items-center gap-1.5 text-small text-warning">
          <CircleAlertIcon className="size-4 shrink-0" aria-hidden />
          {warn}
        </p>
      )}
      {below === "check" && check && (
        <p
          id={`${id}-check`}
          className={cn(
            "flex items-center gap-1.5 text-small transition-colors duration-(--duration-fast)",
            check.met ? "text-success" : "text-muted-foreground",
          )}
        >
          {check.met ? <CircleCheckIcon className="size-4 shrink-0" aria-hidden /> : <CircleIcon className="size-4 shrink-0" aria-hidden />}
          {check.label}
          {check.met && <span className="sr-only">{t("checkMet")}</span>}
        </p>
      )}
      {below === "hint" && (
        <p id={`${id}-hint`} className="text-small text-muted-foreground">
          {hint}
        </p>
      )}
    </div>
  );
}

export function FormError({ message }: { message?: string }) {
  if (!message) return null;
  return (
    <p role="alert" className="flex items-start gap-2 rounded-md border border-danger/20 bg-danger-soft px-3 py-2.5 text-sm text-danger">
      <CircleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
      {message}
    </p>
  );
}

// Spinner inside the button, label stays, disabled while pending (DESIGN_SYSTEM §8.1).
export function SubmitButton({ pending, children }: { pending: boolean; children: React.ReactNode }) {
  return (
    <Button type="submit" size="lg" className="mt-1 w-full" disabled={pending}>
      {pending && <Loader2Icon className="animate-spin" aria-hidden />}
      {children}
    </Button>
  );
}

// "or" rule between two ways of doing the same thing.
export function OrDivider() {
  const t = useTranslations("form");
  return (
    <div className="flex items-center gap-3 text-small text-subtle-foreground" role="separator">
      <span className="h-px flex-1 bg-border" />
      {t("or")}
      <span className="h-px flex-1 bg-border" />
    </div>
  );
}
