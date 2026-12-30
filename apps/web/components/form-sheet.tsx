"use client";

import { useSyncExternalStore } from "react";
import { useTranslations } from "next-intl";
import { cn } from "cn";
import { Loader2Icon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";

const PHONE = "(max-width: 767px)";

function useIsPhone() {
  return useSyncExternalStore(
    (onChange) => {
      const mq = window.matchMedia(PHONE);
      mq.addEventListener("change", onChange);
      return () => mq.removeEventListener("change", onChange);
    },
    () => window.matchMedia(PHONE).matches,
    () => false,
  );
}

// Forms open in a sheet: from the right on tablet and desktop, from the bottom on phone
// (DESIGN_SYSTEM §9). Save sits in a footer that stays visible while the body scrolls.
export function FormSheet({
  open,
  onOpenChange,
  title,
  description,
  submitLabel,
  pending,
  disabled = false,
  hideCancel = false,
  wide = false,
  destructive = false,
  onSubmit,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  submitLabel: string;
  pending: boolean;
  disabled?: boolean;
  hideCancel?: boolean;
  wide?: boolean; // for side-by-side content such as comparing two records
  destructive?: boolean; // the submit can't be undone (a permanent delete)
  onSubmit: (e: React.FormEvent<HTMLFormElement>) => void;
  children: React.ReactNode;
}) {
  const t = useTranslations("common");
  const phone = useIsPhone();
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        side={phone ? "bottom" : "right"}
        className={phone ? "max-h-[90dvh] rounded-t-xl" : cn("w-full", wide ? "data-[side=right]:sm:max-w-2xl" : "data-[side=right]:sm:max-w-lg")}
      >
        <form onSubmit={onSubmit} noValidate className="flex min-h-0 flex-1 flex-col">
          <div className="grid gap-1 border-b p-5 pe-14">
            <SheetTitle className="text-lg font-semibold">{title}</SheetTitle>
            {description && <SheetDescription className="text-sm text-muted-foreground">{description}</SheetDescription>}
          </div>
          <div className="grid flex-1 content-start gap-5 overflow-y-auto p-5">{children}</div>
          <div className="flex justify-end gap-2 border-t p-4 pb-[calc(1rem+env(safe-area-inset-bottom))]">
            {!hideCancel && (
              <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
                {t("cancel")}
              </Button>
            )}
            <Button type="submit" variant={destructive ? "destructive" : "primary"} disabled={pending || disabled}>
              {pending && <Loader2Icon className="animate-spin" aria-hidden />}
              {submitLabel}
            </Button>
          </div>
        </form>
      </SheetContent>
    </Sheet>
  );
}
