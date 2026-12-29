"use client";

import { useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { CircleCheckIcon, CircleXIcon, LogInIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { Cell, DataTable, matchesSearch, NoMatch, SearchField } from "@/components/list-view";
import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { api, reloadTo } from "@/lib/api";

type Tenant = Schemas["PlatformTenant"];

// The platform admin's list of every workspace (PRD §3.1, §5.1): who may use the common bank,
// and a way into each one. Opening a workspace is recorded in its audit log.
export function PlatformTenants({ tenants: initial, currentId }: { tenants: Tenant[]; currentId: string }) {
  const t = useTranslations("platform");
  const locale = useLocale();
  const [tenants, setTenants] = useState(initial);
  const [search, setSearch] = useState("");
  const [opening, setOpening] = useState("");
  const day = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" });
  const shown = tenants.filter((x) => matchesSearch(`${x.name} ${x.slug}`, search));

  async function toggle(x: Tenant) {
    const on = !x.shared_bank_access;
    setTenants((all) => all.map((y) => (y.id === x.id ? { ...y, shared_bank_access: on } : y)));
    const { response } = await api.PUT("/platform/tenants/{tenant_id}/shared-bank", {
      params: { path: { tenant_id: x.id } },
      body: { shared_bank_access: on },
    });
    if (!response.ok) {
      setTenants((all) => all.map((y) => (y.id === x.id ? { ...y, shared_bank_access: !on } : y)));
      return toast.error(t("error"));
    }
    toast.success(t(on ? "bankOn" : "bankOff", { name: x.name }));
  }

  async function open(x: Tenant) {
    setOpening(x.id);
    const { response } = await api.POST("/platform/tenants/{tenant_id}/open", { params: { path: { tenant_id: x.id } } });
    if (response.ok) return reloadTo("/");
    setOpening("");
    toast.error(t("error"));
  }

  return (
    <>
      <PageHeader title={t("title")} />
      <div className="sticky top-14 z-10 border-b bg-background px-4 py-2 md:px-5 xl:px-6">
        <SearchField label={t("search")} value={search} onChange={setSearch} className="sm:max-w-sm" />
      </div>
      <div className="grid gap-3 p-4 md:p-5 xl:p-6">
        <p className="max-w-prose text-sm text-muted-foreground">{t("body")}</p>
        {shown.length === 0 ? (
          <NoMatch>{t("noMatch")}</NoMatch>
        ) : (
          <DataTable
            columns={[
              { label: t("col.workspace") },
              { label: t("col.status"), className: "hidden md:table-cell w-px whitespace-nowrap" },
              { label: t("col.members"), className: "hidden lg:table-cell w-24" },
              { label: t("col.bank") },
              { label: t("col.created"), className: "hidden xl:table-cell w-32" },
              { label: t("col.open"), className: "w-px sr-only" },
            ]}
          >
            {shown.map((x) => (
              <tr key={x.id}>
                <Cell>
                  <p className="font-medium break-words">{x.name}</p>
                  <p className="text-xs break-all text-muted-foreground">
                    {x.slug}
                    {x.id === currentId && <> · {t("here")}</>}
                  </p>
                </Cell>
                <Cell className="hidden md:table-cell">
                  <StatusBadge icon={x.status === "active" ? CircleCheckIcon : CircleXIcon} label={t(`status.${x.status}`)} tone={x.status === "active" ? "info" : "muted"} />
                </Cell>
                <Cell className="hidden tabular-nums lg:table-cell">{x.members}</Cell>
                <Cell>
                  <label className="flex min-h-11 cursor-pointer items-center gap-2 text-sm">
                    <input type="checkbox" className="size-4 accent-primary" checked={x.shared_bank_access} onChange={() => void toggle(x)} />
                    {t(x.shared_bank_access ? "bankAllowed" : "bankNotAllowed")}
                  </label>
                </Cell>
                <Cell className="hidden text-muted-foreground xl:table-cell">{day.format(new Date(x.created_at))}</Cell>
                <Cell>
                  <Button variant="secondary" size="sm" disabled={x.id === currentId || opening !== "" || x.status !== "active"} onClick={() => void open(x)} aria-label={t("openNamed", { name: x.name })}>
                    <LogInIcon aria-hidden />
                    {t("open")}
                  </Button>
                </Cell>
              </tr>
            ))}
          </DataTable>
        )}
      </div>
    </>
  );
}
