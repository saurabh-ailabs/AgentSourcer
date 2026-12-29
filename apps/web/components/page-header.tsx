import Link from "next/link";
import { useTranslations } from "next-intl";
import { ChevronLeftIcon, ChevronRightIcon } from "lucide-react";

type Parent = { href: string; label: string };

// Top bar (DESIGN_SYSTEM §4.3): 56 px, breadcrumb + page title, primary page action on the right.
// The breadcrumb names the module, so a detail page always says where it sits; on phones,
// where it doesn't fit, it becomes a back button.
export function PageHeader({ title, action, parent }: { title: string; action?: React.ReactNode; parent?: Parent }) {
  const t = useTranslations("nav");
  return (
    <header className="sticky top-0 z-10 flex h-14 items-center justify-between gap-4 border-b bg-background px-4 md:px-5 xl:px-6">
      <div className="flex min-w-0 items-center gap-1">
        {parent && (
          <>
            <Link
              href={parent.href}
              aria-label={t("backTo", { module: parent.label })}
              className="-ms-2 flex size-11 shrink-0 items-center justify-center rounded-md text-muted-foreground hover:bg-surface-subtle hover:text-foreground sm:hidden"
            >
              <ChevronLeftIcon className="size-5" aria-hidden />
            </Link>
            <nav aria-label={t("breadcrumb")} className="hidden shrink-0 items-center gap-1 sm:flex">
              <Link
                href={parent.href}
                className="rounded-sm text-xl text-muted-foreground transition-colors duration-(--duration-instant) ease-standard hover:text-foreground md:text-2xl"
              >
                {parent.label}
              </Link>
              <ChevronRightIcon className="size-4 text-subtle-foreground" aria-hidden />
            </nav>
          </>
        )}
        <h1 className="truncate text-xl font-semibold md:text-2xl">{title}</h1>
      </div>
      {action}
    </header>
  );
}
