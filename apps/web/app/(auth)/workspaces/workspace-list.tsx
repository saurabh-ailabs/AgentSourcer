"use client";

import { useState } from "react";
import { CheckIcon, ChevronRightIcon, Loader2Icon } from "lucide-react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import type { Schemas } from "api-client";
import { Button } from "@/components/ui/button";
import { signOut, switchWorkspace } from "@/lib/api";
import { initials } from "@/lib/utils";

export function WorkspaceList({ workspaces, currentId }: { workspaces: Schemas["Workspace"][]; currentId?: string }) {
  const f = useTranslations("form");
  const [pendingId, setPendingId] = useState<string>();

  async function pick(id: string) {
    setPendingId(id);
    if (!(await switchWorkspace(id))) {
      setPendingId(undefined);
      toast.error(f("genericError"));
    }
  }

  return (
    <ul className="grid gap-2">
      {workspaces.map((w) => (
        <li key={w.id}>
          <button
            type="button"
            onClick={() => pick(w.id)}
            disabled={!!pendingId}
            aria-current={w.id === currentId || undefined}
            className="flex min-h-11 w-full items-center gap-3 rounded-lg border px-3 py-2.5 text-left transition-colors duration-(--duration-instant) ease-standard hover:border-subtle-foreground hover:bg-surface-subtle disabled:opacity-50"
          >
            <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-primary-soft text-xs font-semibold text-primary-text" aria-hidden>
              {initials(w.name)}
            </span>
            <span className="grid flex-1">
              <span className="text-sm font-medium">{w.name}</span>
              <span className="text-small text-muted-foreground">{w.slug}</span>
            </span>
            {pendingId === w.id ? (
              <Loader2Icon className="size-4 animate-spin" aria-hidden />
            ) : w.id === currentId ? (
              <CheckIcon className="size-4 text-primary-text" aria-hidden />
            ) : (
              <ChevronRightIcon className="size-4 text-muted-foreground" aria-hidden />
            )}
          </button>
        </li>
      ))}
    </ul>
  );
}

export function SignOutButton() {
  const t = useTranslations("workspaces");
  return (
    <Button variant="secondary" size="lg" className="w-full" onClick={() => signOut()}>
      {t("signOut")}
    </Button>
  );
}
