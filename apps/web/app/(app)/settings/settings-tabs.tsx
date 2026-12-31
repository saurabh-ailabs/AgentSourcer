"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";

const TABS = [
  { href: "/settings/profile", key: "profile" },
  { href: "/settings/notifications", key: "notifications" },
  { href: "/settings/email", key: "email" },
  { href: "/settings/people", key: "people" },
  { href: "/settings/roles", key: "roles" },
  { href: "/settings/business-units", key: "businessUnits" },
  { href: "/settings/teams", key: "teams" },
  { href: "/settings/duplicates", key: "duplicates" },
  { href: "/settings/ai", key: "ai" },
  { href: "/settings/sources", key: "sources" },
  { href: "/settings/careers", key: "careers" },
  { href: "/settings/privacy", key: "privacy" },
  { href: "/settings/audit", key: "audit" },
] as const;

// Underline tabs with an indigo indicator, scrollable on phone (DESIGN_SYSTEM §9).
export function SettingsTabs() {
  const t = useTranslations("settings");
  const pathname = usePathname();
  return (
    <nav aria-label={t("tabsLabel")} className="border-b px-4 md:px-5 xl:px-6">
      <ul className="-mb-px flex gap-6 overflow-x-auto">
        {TABS.map((tab) => (
          <li key={tab.href} className="shrink-0">
            <Link
              href={tab.href}
              aria-current={pathname.startsWith(tab.href) ? "page" : undefined}
              className="flex h-11 items-center border-b-2 border-transparent text-sm text-muted-foreground transition-colors duration-(--duration-fast) ease-standard hover:text-foreground aria-[current=page]:border-primary aria-[current=page]:font-medium aria-[current=page]:text-foreground"
            >
              {t(tab.key)}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
