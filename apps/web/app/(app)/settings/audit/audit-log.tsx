"use client";

import { useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { DownloadIcon, LockIcon, SlidersHorizontalIcon, XIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { FormSheet } from "@/components/form-sheet";
import { Cell, DataTable, NoMatch } from "@/components/list-view";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";

type Page = Schemas["AuditPage"];
type Entry = Page["items"][number];
type Person = { id: string; name: string };
// Dates are whole days (yyyy-mm-dd), turned into times in the browser's timezone when sent.
type Filter = { actor_id?: string; action?: string; object_type?: string; object_id?: string; from?: string; to?: string; object_label?: string };

// Every action the app writes, grouped as the filter shows them (PRD §5.6).
const ACTIONS: Record<string, string[]> = {
  access: ["auth.sign_in", "platform.opened", "platform.request", "platform.shared_bank_changed"],
  people: ["member.role_changed", "member.deactivated", "member.reactivated", "member.profile_changed", "role.created", "role.updated", "role.reset", "role.deleted", "team.created", "team.updated", "team.deleted", "bu.created", "bu.renamed", "bu.deleted"],
  candidates: ["candidate.created", "candidate.updated", "candidate.contacts_viewed", "candidate.exported", "candidate.deleted", "bank.exported", "bank.tagged", "pipeline.bulk_added", "pool.created", "pool.deleted", "import.finished", "application.received"],
  work: ["job.created", "job.updated", "event.created", "event.updated", "event.job_added", "event.job_removed", "process.created", "process.updated", "process.archived", "process.restored", "sourcing.run_started", "sourcing.explain_requested", "careers.posting_changed"],
  settings: ["careers.settings_changed", "duplicate_rules.updated", "llm_key.set", "llm_key.revealed", "llm_key.removed", "connector_token.set", "connector_token.removed", "notifications.defaults_changed", "privacy.block_added", "privacy.block_removed", "audit.exported"],
};
const OBJECTS = ["job", "candidate", "process", "event", "user", "role", "team", "business_unit", "pool", "tenant"] as const;
const LINKS: Record<string, string> = { job: "/jobs/", candidate: "/candidates/", process: "/processes/", event: "/events/" };

function query(f: Filter) {
  const at = (day: string | undefined, next = false) => {
    if (!day) return undefined;
    const d = new Date(`${day}T00:00`);
    if (next) d.setDate(d.getDate() + 1);
    return d.toISOString();
  };
  return { actor_id: f.actor_id, action: f.action, object_type: f.object_type, object_id: f.object_id, since: at(f.from), until: at(f.to, true) };
}

// Settings → Audit log (PRD §5.6): who did what, newest first. Nobody can change it; it only reads.
export function AuditLog({ initial, people, timezone }: { initial: Page | null; people: Person[]; timezone: string }) {
  const t = useTranslations("audit");
  const locale = useLocale();
  const [page, setPage] = useState(initial);
  const [filter, setFilter] = useState<Filter>({});
  const [sheet, setSheet] = useState(false);
  const [pending, setPending] = useState(false);
  if (!page) return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;
  const when = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: timezone });
  const action = (code: string) => (t.has(`actions.${code.replace(".", "_")}`) ? t(`actions.${code.replace(".", "_")}`) : code);
  const person = (id?: string) => people.find((p) => p.id === id)?.name ?? t("someone");

  async function load(f: Filter, cursor?: string) {
    setPending(true);
    const { data } = await api.GET("/settings/audit", { params: { query: { ...query(f), cursor } } });
    setPending(false);
    if (!data) return toast.error(t("error"));
    setPage(cursor && page ? { items: [...page.items, ...data.items], next_cursor: data.next_cursor } : data);
  }

  function apply(f: Filter) {
    setFilter(f);
    void load(f);
  }

  async function exportCsv() {
    const { data, error } = await api.POST("/settings/audit/export", { body: query(filter), parseAs: "blob" });
    if (error || !data) return toast.error(t("error"));
    const url = URL.createObjectURL(data as Blob);
    Object.assign(document.createElement("a"), { href: url, download: "audit-log.csv" }).click();
    URL.revokeObjectURL(url);
  }

  const chips: { key: keyof Filter; label: string }[] = [];
  if (filter.actor_id) chips.push({ key: "actor_id", label: t("chipPerson", { name: person(filter.actor_id) }) });
  if (filter.action) chips.push({ key: "action", label: action(filter.action) });
  if (filter.object_type && !filter.object_id) chips.push({ key: "object_type", label: t(`objects.${filter.object_type}`) });
  if (filter.object_id) chips.push({ key: "object_id", label: t("chipItem", { name: filter.object_label ?? t(`objects.${filter.object_type}`) }) });
  if (filter.from) chips.push({ key: "from", label: t("chipFrom", { date: filter.from }) });
  if (filter.to) chips.push({ key: "to", label: t("chipTo", { date: filter.to }) });
  const without = (key: keyof Filter): Filter => {
    const f = { ...filter, [key]: undefined };
    if (key === "object_id") f.object_type = f.object_label = undefined;
    return f;
  };

  return (
    <section aria-labelledby="audit-title" className="grid gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="audit-title" className="text-base font-semibold">{t("title")}</h2>
          <p className="mt-1 max-w-prose text-sm text-muted-foreground">{t("intro")}</p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => setSheet(true)} aria-haspopup="dialog">
            <SlidersHorizontalIcon aria-hidden />
            {t("filters")}
          </Button>
          <Button variant="secondary" onClick={() => void exportCsv()}>
            <DownloadIcon aria-hidden />
            {t("export")}
          </Button>
        </div>
      </div>

      {chips.length > 0 && (
        <ul aria-label={t("activeFilters")} className="flex flex-wrap items-center gap-2">
          {chips.map((ch) => (
            <li key={ch.key}>
              <button type="button" onClick={() => apply(without(ch.key))} aria-label={t("removeFilter", { name: ch.label })} className="flex h-8 items-center gap-1 rounded-full border bg-surface ps-3 pe-2 text-xs transition-colors duration-(--duration-fast) ease-standard hover:bg-surface-subtle pointer-coarse:h-11">
                {ch.label}
                <XIcon className="size-3.5 text-muted-foreground" aria-hidden />
              </button>
            </li>
          ))}
          <li>
            <Button variant="ghost" size="sm" onClick={() => apply({})}>{t("clearAll")}</Button>
          </li>
        </ul>
      )}

      {page.items.length === 0 ? (
        <NoMatch>{chips.length ? t("noMatch") : t("empty")}</NoMatch>
      ) : (
        <DataTable columns={[{ label: t("colWhen"), className: "hidden w-44 md:table-cell" }, { label: t("colWho"), className: "hidden w-48 md:table-cell" }, { label: t("colWhat") }, { label: t("colItem"), className: "hidden md:table-cell" }]}>
          {page.items.map((e) => (
            <tr key={e.id} className="align-top">
              <Cell className="hidden whitespace-nowrap text-muted-foreground tabular-nums md:table-cell">{when.format(new Date(e.created_at))}</Cell>
              <Cell className="hidden md:table-cell"><Actor e={e} /></Cell>
              <Cell>
                <span className="font-medium">{action(e.action)}</span>
                <span className="mt-0.5 block text-xs text-muted-foreground md:hidden"><Actor e={e} /> · <span className="tabular-nums">{when.format(new Date(e.created_at))}</span></span>
                <Details e={e} />
                <span className="mt-1 block md:hidden"><Item e={e} onFilter={apply} filter={filter} /></span>
              </Cell>
              <Cell className="hidden md:table-cell"><Item e={e} onFilter={apply} filter={filter} /></Cell>
            </tr>
          ))}
        </DataTable>
      )}
      {page.next_cursor && (
        <div className="flex justify-center">
          <Button variant="secondary" disabled={pending} onClick={() => void load(filter, page.next_cursor ?? undefined)}>{t("more")}</Button>
        </div>
      )}

      {sheet && <FiltersSheet filter={filter} people={people} action={action} onClose={() => setSheet(false)} onApply={(f) => { setSheet(false); apply(f); }} />}
    </section>
  );
}

function Actor({ e }: { e: Entry }) {
  const t = useTranslations("audit");
  if (e.actor_type === "platform_support") return <>{t("platformSupport", { name: e.actor_name ?? "" })}</>;
  if (e.actor_type === "system") return <>{t("system")}</>;
  return <>{e.actor_name ?? t("someone")}</>;
}

// Ids and keys only (no personal data is stored in the log), shown as they are.
function Details({ e }: { e: Entry }) {
  const parts = Object.entries(e.metadata).map(([k, v]) => `${k}: ${v}`);
  if (e.ip) parts.push(`ip: ${e.ip}`);
  if (!parts.length) return null;
  return <span className="mt-0.5 block break-all font-mono text-xs text-muted-foreground">{parts.join(" · ")}</span>;
}

function Item({ e, filter, onFilter }: { e: Entry; filter: Filter; onFilter: (f: Filter) => void }) {
  const t = useTranslations("audit");
  if (!e.object_type || e.object_type === "tenant") return <span className="text-muted-foreground">{t("objects.tenant")}</span>;
  const kind = t.has(`objects.${e.object_type}`) ? t(`objects.${e.object_type}`) : e.object_type;
  const name = e.object_name ?? t("gone");
  const href = e.object_id && e.object_name && LINKS[e.object_type] ? LINKS[e.object_type] + e.object_id : null;
  return (
    <span className="flex flex-wrap items-center gap-x-2">
      <span className="text-muted-foreground">{kind}:</span>
      {href ? <Link href={href} className="text-primary-text underline-offset-2 hover:underline">{name}</Link> : <span>{name}</span>}
      {e.object_id && filter.object_id !== e.object_id && (
        <button type="button" onClick={() => onFilter({ ...filter, object_type: e.object_type ?? undefined, object_id: e.object_id ?? undefined, object_label: name })} className="inline-flex h-8 items-center text-xs text-muted-foreground underline underline-offset-2 hover:text-foreground pointer-coarse:h-11">
          {t("history")}
        </button>
      )}
    </span>
  );
}

function FiltersSheet({ filter, people, action, onClose, onApply }: { filter: Filter; people: Person[]; action: (code: string) => string; onClose: () => void; onApply: (f: Filter) => void }) {
  const t = useTranslations("audit");
  const [f, setF] = useState(filter);
  const set = (key: keyof Filter, v: string) => setF({ ...f, [key]: v || undefined });
  return (
    <FormSheet open onOpenChange={(v) => !v && onClose()} title={t("filters")} submitLabel={t("apply")} pending={false} onSubmit={(e) => { e.preventDefault(); onApply(f); }}>
      <div className="grid gap-4">
        <div className="grid gap-1.5">
          <Label htmlFor="audit-person">{t("person")}</Label>
          <Select id="audit-person" value={f.actor_id ?? ""} onChange={(e) => set("actor_id", e.target.value)}>
            <option value="">{t("anyone")}</option>
            {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="audit-action">{t("action")}</Label>
          <Select id="audit-action" value={f.action ?? ""} onChange={(e) => set("action", e.target.value)}>
            <option value="">{t("anyAction")}</option>
            {Object.entries(ACTIONS).map(([group, codes]) => (
              <optgroup key={group} label={t(`groups.${group}`)}>
                {codes.map((c) => <option key={c} value={c}>{action(c)}</option>)}
              </optgroup>
            ))}
          </Select>
        </div>
        {!f.object_id && (
          <div className="grid gap-1.5">
            <Label htmlFor="audit-object">{t("object")}</Label>
            <Select id="audit-object" value={f.object_type ?? ""} onChange={(e) => set("object_type", e.target.value)}>
              <option value="">{t("anyObject")}</option>
              {OBJECTS.map((o) => <option key={o} value={o}>{t(`objects.${o}`)}</option>)}
            </Select>
          </div>
        )}
        <div className="grid grid-cols-2 gap-3">
          <div className="grid gap-1.5">
            <Label htmlFor="audit-from">{t("from")}</Label>
            <Input id="audit-from" type="date" value={f.from ?? ""} max={f.to} onChange={(e) => set("from", e.target.value)} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="audit-to">{t("to")}</Label>
            <Input id="audit-to" type="date" value={f.to ?? ""} min={f.from} onChange={(e) => set("to", e.target.value)} />
          </div>
        </div>
      </div>
    </FormSheet>
  );
}
