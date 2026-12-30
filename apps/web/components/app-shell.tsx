"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BellIcon,
  BriefcaseBusinessIcon,
  CalendarDaysIcon,
  ChartColumnIcon,
  ChevronsUpDownIcon,
  EllipsisIcon,
  HouseIcon,
  LogOutIcon,
  PanelLeftCloseIcon,
  PanelLeftOpenIcon,
  SettingsIcon,
  ShieldAlertIcon,
  ShieldIcon,
  UsersIcon,
  WorkflowIcon,
  type LucideIcon,
} from "lucide-react";
import { useTheme } from "next-themes";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { cn } from "cn";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { signOut, switchWorkspace } from "@/lib/api";
import { initials } from "@/lib/utils";
import type { Me } from "@/lib/session";

type NavKey = "home" | "jobs" | "events" | "candidates" | "processes" | "dashboards" | "settings" | "platform";
type NavItem = { key: NavKey; href: string; icon: LucideIcon };

// DESIGN_SYSTEM §4.3 order. Phone tabs: Home, Jobs, Candidates, Events + More.
const NAV: NavItem[] = [
  { key: "home", href: "/", icon: HouseIcon },
  { key: "jobs", href: "/jobs", icon: BriefcaseBusinessIcon },
  { key: "events", href: "/events", icon: CalendarDaysIcon },
  { key: "candidates", href: "/candidates", icon: UsersIcon },
  { key: "processes", href: "/processes", icon: WorkflowIcon },
  { key: "dashboards", href: "/dashboards", icon: ChartColumnIcon },
  { key: "settings", href: "/settings", icon: SettingsIcon },
];
// Only for platform admins (PRD §3.1): their own area above every workspace.
const PLATFORM: NavItem = { key: "platform", href: "/platform", icon: ShieldIcon };
const navFor = (me: Me) => (me.platform_admin ? [...NAV, PLATFORM] : NAV);
const PHONE_TABS: NavKey[] = ["home", "jobs", "candidates", "events"];
const THEMES = ["system", "light", "dark"] as const;

function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

async function pickWorkspace(id: string, errorText: string) {
  if (!(await switchWorkspace(id))) toast.error(errorText);
}

// New saved-search matches, on the Candidates item (PRD §8.5).
// The bell's unread count, live over SSE (the browser reconnects when the stream ends).
function useUnread() {
  const [unread, setUnread] = useState(0);
  useEffect(() => {
    const es = new EventSource("/api/notifications/events");
    es.onmessage = (e) => setUnread((JSON.parse(e.data) as { unread: number }).unread);
    return () => es.close();
  }, []);
  return unread;
}

function BellLink({ pathname, unread, labelClass, expanded }: { pathname: string; unread: number; labelClass: string; expanded: boolean }) {
  const t = useTranslations("nav");
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Link
          href="/notifications"
          aria-current={isActive(pathname, "/notifications") ? "page" : undefined}
          className="relative flex h-10 items-center gap-3 rounded-md px-2.5 text-sm text-muted-foreground hover:bg-surface hover:text-foreground aria-[current=page]:bg-primary-soft aria-[current=page]:font-medium aria-[current=page]:text-primary-text pointer-coarse:h-11"
        >
          <BellIcon className="size-5 shrink-0" aria-hidden />
          <span className={labelClass}>{t("notifications")}</span>
          <NewCount count={unread} className={expanded ? "ms-auto" : "absolute end-0 top-0 xl:static xl:ms-auto"} />
        </Link>
      </TooltipTrigger>
      <TooltipContent side="right" className={expanded ? "hidden" : "xl:hidden"}>
        {t("notifications")}
      </TooltipContent>
    </Tooltip>
  );
}

function NewCount({ count, className }: { count: number; className?: string }) {
  const t = useTranslations("nav");
  if (count < 1) return null;
  return (
    <>
      <span className={cn("rounded-full bg-primary px-1.5 text-xs leading-5 font-medium tabular-nums text-primary-foreground", className)} aria-hidden>
        {count > 99 ? "99+" : count}
      </span>
      <span className="sr-only">{t("newCount", { count })}</span>
    </>
  );
}

export function AppShell({ me, alerts, children }: { me: Me; alerts: number; children: React.ReactNode }) {
  const pathname = usePathname();
  const t = useTranslations("nav");
  // Tablet only: the sidebar is an icon rail (64 px) that can expand to 240 px. Desktop is always 240.
  const [expanded, setExpanded] = useState(false);
  const labelClass = expanded ? "" : "md:sr-only xl:not-sr-only";
  const unread = useUnread();

  return (
    <div className="flex min-h-dvh">
      <aside
        className={cn(
          "sticky top-0 hidden h-dvh shrink-0 flex-col border-r bg-surface-subtle md:flex xl:w-60",
          expanded ? "md:w-60" : "md:w-16",
        )}
      >
        <div className="p-3">
          <WorkspaceSwitcher me={me} labelClass={labelClass} />
        </div>
        <nav aria-label={t("label")} className="flex-1 overflow-y-auto px-3">
          <ul className="grid gap-1">
            {navFor(me).map((item) => (
              <li key={item.key}>
                <Tooltip>
                  <TooltipTrigger asChild>
                    <Link
                      href={item.href}
                      aria-current={isActive(pathname, item.href) ? "page" : undefined}
                      className="relative flex h-10 items-center gap-3 rounded-md px-2.5 text-sm text-muted-foreground transition-colors duration-(--duration-instant) ease-standard hover:bg-surface hover:text-foreground aria-[current=page]:bg-primary-soft aria-[current=page]:font-medium aria-[current=page]:text-primary-text pointer-coarse:h-11"
                    >
                      <item.icon className="size-5 shrink-0" aria-hidden />
                      <span className={labelClass}>{t(item.key)}</span>
                      {item.key === "candidates" && <NewCount count={alerts} className={expanded ? "ms-auto" : "absolute end-0 top-0 xl:static xl:ms-auto"} />}
                    </Link>
                  </TooltipTrigger>
                  <TooltipContent side="right" className={expanded ? "hidden" : "xl:hidden"}>
                    {t(item.key)}
                  </TooltipContent>
                </Tooltip>
              </li>
            ))}
          </ul>
        </nav>
        <div className="grid gap-1 border-t p-3">
          <button
            type="button"
            onClick={() => setExpanded(!expanded)}
            aria-expanded={expanded}
            aria-label={expanded ? t("collapse") : t("expand")}
            className="flex h-10 items-center rounded-md px-2.5 text-muted-foreground hover:bg-surface hover:text-foreground xl:hidden pointer-coarse:h-11"
          >
            {expanded ? <PanelLeftCloseIcon className="size-5" aria-hidden /> : <PanelLeftOpenIcon className="size-5" aria-hidden />}
          </button>
          <BellLink pathname={pathname} unread={unread} labelClass={labelClass} expanded={expanded} />
          <UserMenu me={me} labelClass={labelClass} />
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col pb-[calc(3.5rem+env(safe-area-inset-bottom))] md:pb-0">
        {me.platform_access && <PlatformBanner me={me} />}
        <main id="main" className="flex-1">
          {children}
        </main>
      </div>

      <PhoneTabs me={me} pathname={pathname} alerts={alerts} unread={unread} />
    </div>
  );
}

// Inside another workspace as platform admin: shown on top of every page, so it is never forgotten.
function PlatformBanner({ me }: { me: Me }) {
  const t = useTranslations("platform");
  const f = useTranslations("form");
  const own = me.workspaces[0];
  return (
    <div role="status" className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-warning/30 bg-warning-soft px-4 py-2 text-sm md:px-5 xl:px-6">
      <ShieldAlertIcon className="size-4 shrink-0 text-warning" aria-hidden />
      <p className="min-w-0 flex-1">{t("banner", { name: me.workspace?.name ?? "" })}</p>
      <Link href="/platform" className="font-medium text-primary-text underline-offset-4 hover:underline">
        {t("backToPlatform")}
      </Link>
      {own && (
        <button type="button" onClick={() => void pickWorkspace(own.id, f("genericError"))} className="min-h-11 font-medium text-primary-text underline-offset-4 hover:underline md:min-h-0">
          {t("leave", { name: own.name })}
        </button>
      )}
    </div>
  );
}

function WorkspaceSwitcher({ me, labelClass }: { me: Me; labelClass: string }) {
  const t = useTranslations("userMenu");
  const f = useTranslations("form");
  const name = me.workspace?.name ?? "";
  const badge = (
    <span className="flex size-8 shrink-0 items-center justify-center rounded-md bg-primary text-xs font-semibold text-primary-foreground" aria-hidden>
      {initials(name)}
    </span>
  );
  if (me.workspaces.length < 2) {
    return (
      <div className="flex h-11 items-center gap-3 px-1">
        {badge}
        <span className={cn("truncate text-sm font-semibold", labelClass)}>{name}</span>
      </div>
    );
  }
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={t("switchWorkspace")}
        className="flex h-11 w-full items-center gap-3 rounded-md px-1 text-left hover:bg-surface"
      >
        {badge}
        <span className={cn("flex-1 truncate text-sm font-semibold", labelClass)}>{name}</span>
        <ChevronsUpDownIcon className={cn("size-4 text-muted-foreground", labelClass)} aria-hidden />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-60">
        <DropdownMenuLabel>{t("switchWorkspace")}</DropdownMenuLabel>
        <DropdownMenuRadioGroup value={me.workspace?.id} onValueChange={(id) => pickWorkspace(id, f("genericError"))}>
          {me.workspaces.map((w) => (
            <DropdownMenuRadioItem key={w.id} value={w.id}>
              {w.name}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function UserMenu({ me, labelClass }: { me: Me; labelClass: string }) {
  const t = useTranslations("userMenu");
  const { theme, setTheme } = useTheme();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={t("open")}
        className="flex h-11 w-full items-center gap-3 rounded-md px-1 text-left hover:bg-surface"
      >
        <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary-soft text-xs font-semibold text-primary-text" aria-hidden>
          {initials(me.user.full_name)}
        </span>
        <span className={cn("grid min-w-0 flex-1", labelClass)}>
          <span className="truncate text-sm font-medium">{me.user.full_name}</span>
          <span className="truncate text-xs text-muted-foreground">{me.user.email}</span>
        </span>
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" align="start" className="w-60">
        <DropdownMenuLabel>{t("theme")}</DropdownMenuLabel>
        <DropdownMenuRadioGroup value={theme} onValueChange={setTheme}>
          {THEMES.map((value) => (
            <DropdownMenuRadioItem key={value} value={value}>
              {t(value)}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => signOut()}>
          <LogOutIcon aria-hidden />
          {t("signOut")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function PhoneTabs({ me, pathname, alerts, unread }: { me: Me; pathname: string; alerts: number; unread: number }) {
  const t = useTranslations("nav");
  const u = useTranslations("userMenu");
  const f = useTranslations("form");
  const { theme, setTheme } = useTheme();
  const tabs = NAV.filter((item) => PHONE_TABS.includes(item.key));
  const more = navFor(me).filter((item) => !PHONE_TABS.includes(item.key));
  const tabClass =
    "relative flex h-14 flex-1 flex-col items-center justify-center gap-0.5 text-xs font-medium text-muted-foreground aria-[current=page]:text-primary-text";
  const rowClass = "flex min-h-11 w-full items-center gap-3 rounded-md px-3 text-sm hover:bg-surface-subtle";

  return (
    <nav
      aria-label={t("label")}
      className="fixed inset-x-0 bottom-0 z-10 flex border-t bg-surface pb-[env(safe-area-inset-bottom)] md:hidden"
    >
      {tabs.map((item) => (
        <Link
          key={item.key}
          href={item.href}
          aria-current={isActive(pathname, item.href) ? "page" : undefined}
          className={tabClass}
        >
          <item.icon className="size-5" aria-hidden />
          {t(item.key)}
          {item.key === "candidates" && <NewCount count={alerts} className="absolute top-1 start-1/2 ms-1.5" />}
        </Link>
      ))}
      <Sheet>
        <SheetTrigger
          className={tabClass}
          aria-current={more.some((item) => isActive(pathname, item.href)) ? "page" : undefined}
        >
          <EllipsisIcon className="size-5" aria-hidden />
          {t("more")}
          <NewCount count={unread} className="absolute top-1 start-1/2 ms-1.5" />
        </SheetTrigger>
        <SheetContent side="bottom" className="max-h-[90dvh] overflow-y-auto rounded-t-xl p-4 pb-[calc(1rem+env(safe-area-inset-bottom))]">
          <SheetTitle className="sr-only">{t("more")}</SheetTitle>
          <ul className="grid gap-1">
            <li>
              <Link href="/notifications" aria-current={isActive(pathname, "/notifications") ? "page" : undefined} className={cn(rowClass, "aria-[current=page]:bg-primary-soft aria-[current=page]:text-primary-text")}>
                <BellIcon className="size-5" aria-hidden />
                {t("notifications")}
                <NewCount count={unread} />
              </Link>
            </li>
            {more.map((item) => (
              <li key={item.key}>
                <Link
                  href={item.href}
                  aria-current={isActive(pathname, item.href) ? "page" : undefined}
                  className={cn(rowClass, "aria-[current=page]:bg-primary-soft aria-[current=page]:text-primary-text")}
                >
                  <item.icon className="size-5" aria-hidden />
                  {t(item.key)}
                </Link>
              </li>
            ))}
          </ul>
          {me.workspaces.length > 1 && (
            <section className="grid gap-1 border-t pt-3">
              <h2 className="px-3 text-xs font-medium text-muted-foreground">{u("switchWorkspace")}</h2>
              {me.workspaces.map((w) => (
                <button
                  key={w.id}
                  type="button"
                  aria-current={w.id === me.workspace?.id || undefined}
                  onClick={() => pickWorkspace(w.id, f("genericError"))}
                  className={cn(rowClass, "aria-[current=true]:font-semibold")}
                >
                  {w.name}
                </button>
              ))}
            </section>
          )}
          <section className="grid gap-2 border-t pt-3">
            <h2 className="px-3 text-xs font-medium text-muted-foreground">{u("theme")}</h2>
            <div role="radiogroup" aria-label={u("theme")} className="grid grid-cols-3 gap-1 rounded-md bg-surface-subtle p-1">
              {THEMES.map((value) => (
                <button
                  key={value}
                  type="button"
                  role="radio"
                  aria-checked={theme === value}
                  onClick={() => setTheme(value)}
                  className="h-11 rounded-md text-sm aria-checked:bg-surface aria-checked:font-medium"
                >
                  {u(value)}
                </button>
              ))}
            </div>
          </section>
          <div className="border-t pt-3">
            <button type="button" onClick={() => signOut()} className={rowClass}>
              <LogOutIcon className="size-5" aria-hidden />
              {u("signOut")}
            </button>
          </div>
        </SheetContent>
      </Sheet>
    </nav>
  );
}
