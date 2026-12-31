"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { cn } from "cn";
import { ArrowDownIcon, ArrowUpIcon, CheckIcon, ChevronDownIcon, FileImageIcon, LayoutGridIcon, LockIcon, PlusIcon, SlidersHorizontalIcon, Trash2Icon, XIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { downloadPng } from "@/components/chart";
import { EmptyState } from "@/components/empty-state";
import { FormSheet } from "@/components/form-sheet";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import { withUndo } from "@/lib/undo";
import { type Data, type Size, type WidgetId, WIDGET_IDS, WIDGETS } from "./widgets";

type Widget = { id: WidgetId; size: Size };
type Layout = Schemas["Layout"];
type Option = { id: string; name: string };
type Scope = { bu_id?: string; team_id?: string; owner_id?: string; job_id?: string; event_id?: string };
const RANGES = ["30", "90", "365", "all"] as const;
type Range = (typeof RANGES)[number];
const SIZES: Size[] = ["s", "m", "l", "xl"];
const KEY = "dashboard.layout";

// Built-in starting points; anyone can copy one into a layout of their own.
const TEMPLATES: Record<string, Widget[]> = {
  leadership: [
    { id: "kpis", size: "xl" }, { id: "funnel", size: "m" }, { id: "trend", size: "m" },
    { id: "sources", size: "s" }, { id: "conversion", size: "s" }, { id: "scores", size: "s" },
    { id: "waits", size: "l" }, { id: "team", size: "s" }, { id: "jobs", size: "l" }, { id: "bank", size: "s" },
  ],
  recruiter: [
    { id: "kpis", size: "xl" }, { id: "jobs", size: "l" }, { id: "team", size: "s" },
    { id: "waits", size: "xl" }, { id: "funnel", size: "m" }, { id: "sources", size: "m" },
  ],
  sourcing: [
    { id: "kpis", size: "xl" }, { id: "sources", size: "s" }, { id: "conversion", size: "s" }, { id: "sourcing", size: "s" },
    { id: "scores", size: "m" }, { id: "bank", size: "m" }, { id: "funnel", size: "xl" },
  ],
  drive: [
    { id: "kpis", size: "xl" }, { id: "trend", size: "xl" }, { id: "funnel", size: "m" }, { id: "due", size: "m" },
    { id: "compare", size: "xl" }, { id: "where", size: "m" }, { id: "team", size: "m" },
  ],
};

// The last layout picked. shortcut: remembered per browser, not per person; store it on the
// member when people ask for it to follow them between devices.
const listeners = new Set<() => void>();
function useChosen(): [string, (key: string) => void] {
  const value = useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => localStorage.getItem(KEY) ?? "t:leadership",
    () => "t:leadership",
  );
  return [value, (key) => {
    localStorage.setItem(KEY, key);
    listeners.forEach((l) => l());
  }];
}

// Six columns on desktop, two on iPad, one on phone (PRD §12.1).
const SPAN: Record<Size, string> = { s: "xl:col-span-2", m: "xl:col-span-3", l: "md:col-span-2 xl:col-span-4", xl: "md:col-span-2 xl:col-span-6" };

// Dashboards (PRD §11): how hiring is going across the jobs this person can see, narrowed by
// unit, team, owner, job or event. People pick a built-in layout or save their own (shared
// read-only with a team if they like) and arrange the widgets with buttons, not dragging.
export function WorkspaceDashboard({ allowed, units, teams, myTeams, people, jobs, events }: { allowed: boolean; units: Option[]; teams: Option[]; myTeams: Option[]; people: Option[]; jobs: Option[]; events: Option[] }) {
  const t = useTranslations("dashboards");
  const board = useRef<HTMLDivElement>(null);
  const [saving, setSaving] = useState(false);
  const [range, setRange] = useState<Range>("90");
  const [scope, setScope] = useState<Scope>({});
  const [sheet, setSheet] = useState<null | "filters" | "save" | "edit">(null);
  const [data, setData] = useState<Data | null>(null);
  const [saved, setSaved] = useState<Layout[]>([]);
  const [chosen, setChosen] = useChosen();
  const [draft, setDraft] = useState<Widget[] | null>(null);

  const reload = useCallback(() => api.GET("/dashboards/layouts").then(({ data: d }) => setSaved(d ?? [])), []);
  useEffect(() => {
    if (allowed) void api.GET("/dashboards/layouts").then(({ data: d }) => setSaved(d ?? []));
  }, [allowed]);
  useEffect(() => {
    if (!allowed) return;
    const since = range === "all" ? undefined : new Date(Date.now() - Number(range) * 86_400_000).toISOString();
    let live = true;
    void api.GET("/dashboards/workspace", { params: { query: { since, ...scope } } }).then(({ data: d }) => {
      if (live) setData(d ?? null);
    });
    return () => {
      live = false;
    };
  }, [allowed, range, scope]);

  if (!allowed) return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;

  const own = chosen.startsWith("v:") ? saved.find((l) => l.id === chosen.slice(2)) : undefined;
  const template = own ? null : chosen.startsWith("t:") && TEMPLATES[chosen.slice(2)] ? chosen.slice(2) : "leadership";
  const name = own ? own.name : t(`templates.${template}`);
  const widgets: Widget[] = draft ?? (own ? own.widgets : TEMPLATES[template ?? "leadership"]);
  const pick = (key: string) => {
    setDraft(null);
    setChosen(key);
  };

  const nameOf = (list: Option[], id?: string) => list.find((o) => o.id === id)?.name ?? "";
  const chips = ([["bu_id", units], ["team_id", teams], ["owner_id", people], ["job_id", jobs], ["event_id", events]] as const)
    .filter(([key]) => scope[key])
    .map(([key, list]) => ({ key, label: t(`chip.${key}`, { name: nameOf(list, scope[key]) }) }));

  const move = (i: number, by: number) => setDraft((d) => {
    const w = [...(d ?? widgets)];
    [w[i], w[i + by]] = [w[i + by], w[i]];
    return w;
  });
  const resize = (i: number, size: Size) => setDraft((d) => (d ?? widgets).map((w, j) => (j === i ? { ...w, size } : w)));
  const remove = (i: number) => setDraft((d) => (d ?? widgets).filter((_, j) => j !== i));
  const hidden = WIDGET_IDS.filter((id) => !widgets.some((w) => w.id === id));

  async function saveOwn() {
    if (!own || !draft) return;
    const { error } = await api.PATCH("/dashboards/layouts/{layout_id}", { params: { path: { layout_id: own.id } }, body: { widgets: draft } });
    if (error) return toast.error(t("errors.save"));
    await reload();
    setDraft(null);
    toast.success(t("savedLayout", { name: own.name }));
  }

  function removeLayout(l: Layout) {
    setSaved((s) => s.filter((x) => x.id !== l.id));
    pick("t:leadership");
    withUndo({
      message: t("deletedLayout", { name: l.name }),
      undoLabel: t("undo"),
      commit: async () => {
        await api.DELETE("/dashboards/layouts/{layout_id}", { params: { path: { layout_id: l.id } } });
      },
      undo: () => {
        setSaved((s) => [...s, l].sort((a, b) => a.name.localeCompare(b.name)));
        pick(`v:${l.id}`);
      },
    });
  }

  async function image() {
    if (!board.current) return;
    setSaving(true);
    try {
      const slug = (v: string) => v.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
      await downloadPng(board.current, [slug(name) || "dashboard", slug(t(`rangesShort.${range}`))].join("-"), t("imageMaking"));
    } catch {
      toast.error(t("imageFailed"));
    } finally {
      setSaving(false);
    }
  }
  const mine = saved.filter((l) => l.mine);
  const shared = saved.filter((l) => !l.mine);

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <div role="radiogroup" aria-label={t("range")} className="flex rounded-md bg-surface-subtle p-0.5">
          {RANGES.map((r) => (
            <button key={r} type="button" role="radio" aria-checked={range === r} onClick={() => { setData(null); setRange(r); }}
              className={cn("h-8 rounded-sm px-3 text-sm font-medium transition-colors duration-(--duration-fast) ease-standard pointer-coarse:h-11",
                range === r ? "bg-surface text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground")}>
              {t(`rangesShort.${r}`)}
            </button>
          ))}
        </div>
        <Button variant="secondary" onClick={() => setSheet("filters")} aria-haspopup="dialog">
          <SlidersHorizontalIcon aria-hidden />
          {chips.length ? t("filtersCount", { count: chips.length }) : t("filters")}
        </Button>
        <div className="ms-auto flex flex-wrap gap-2">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="secondary" disabled={!!draft} aria-label={t("layoutPicker", { name })}>
                <LayoutGridIcon aria-hidden />
                <span className="max-w-48 truncate">{name}</span>
                <ChevronDownIcon aria-hidden />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-64">
              <DropdownMenuLabel>{t("templatesLabel")}</DropdownMenuLabel>
              {Object.keys(TEMPLATES).map((k) => <LayoutItem key={k} label={t(`templates.${k}`)} on={template === k} onSelect={() => pick(`t:${k}`)} />)}
              {mine.length > 0 && <><DropdownMenuSeparator /><DropdownMenuLabel>{t("myLayouts")}</DropdownMenuLabel></>}
              {mine.map((l) => <LayoutItem key={l.id} label={l.name} on={own?.id === l.id} onSelect={() => pick(`v:${l.id}`)} />)}
              {shared.length > 0 && <><DropdownMenuSeparator /><DropdownMenuLabel>{t("sharedLayouts")}</DropdownMenuLabel></>}
              {shared.map((l) => <LayoutItem key={l.id} label={l.name} on={own?.id === l.id} onSelect={() => pick(`v:${l.id}`)} />)}
              {own?.mine && (
                <>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onSelect={() => setSheet("edit")}>{t("renameShare")}</DropdownMenuItem>
                  <DropdownMenuItem variant="destructive" onSelect={() => removeLayout(own)}><Trash2Icon aria-hidden />{t("deleteLayout")}</DropdownMenuItem>
                </>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
          {!draft && (
            <Button variant="secondary" disabled={!data || !widgets.length || saving} onClick={() => void image()}>
              <FileImageIcon aria-hidden />
              {t("downloadImage")}
            </Button>
          )}
          {!draft && <Button variant="secondary" onClick={() => setDraft(widgets)}>{t("customize")}</Button>}
        </div>
      </div>

      {chips.length > 0 && (
        <ul aria-label={t("activeFilters")} className="flex flex-wrap items-center gap-2">
          {chips.map((ch) => (
            <li key={ch.key}>
              <button type="button" onClick={() => { setData(null); setScope({ ...scope, [ch.key]: undefined }); }} aria-label={t("removeFilter", { name: ch.label })} className="flex h-8 items-center gap-1 rounded-full border bg-surface ps-3 pe-2 text-xs transition-colors duration-(--duration-fast) ease-standard hover:bg-surface-subtle pointer-coarse:h-11">
                {ch.label}
                <XIcon className="size-3.5 text-muted-foreground" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}

      {draft && (
        <div className="sticky top-2 z-10 flex flex-wrap items-center gap-2 rounded-lg border bg-surface-raised p-3 shadow-sm" role="region" aria-label={t("customizing", { name })}>
          <p className="me-auto text-sm"><span className="font-medium">{t("customizing", { name })}</span> <span className="text-muted-foreground">{t("customizeHint")}</span></p>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="secondary" disabled={!hidden.length}><PlusIcon aria-hidden />{t("addWidget")}</Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-72">
              {hidden.map((id) => (
                <DropdownMenuItem key={id} onSelect={() => setDraft([...widgets, { id, size: id === "kpis" ? "xl" : "m" }])} className="grid items-start gap-0.5">
                  <span className="font-medium">{t(`w.${id}.title`)}</span>
                  <span className="text-xs text-muted-foreground">{t(`w.${id}.pick`)}</span>
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
          <Button variant="ghost" onClick={() => setDraft(null)}>{t("cancel")}</Button>
          {own?.mine && <Button variant="secondary" onClick={() => void saveOwn()}>{t("save")}</Button>}
          <Button onClick={() => setSheet("save")} disabled={!draft.length}>{t("saveAsNew")}</Button>
        </div>
      )}

      {!data ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-6" role="status" aria-label={t("loading")}>
          {widgets.map((w, i) => <div key={i} className={cn("h-48 animate-pulse rounded-lg bg-surface-subtle motion-reduce:animate-none", SPAN[w.size], w.id === "kpis" && "h-28")} />)}
        </div>
      ) : widgets.length === 0 ? (
        <EmptyState icon={LayoutGridIcon} title={t("emptyTitle")} body={t("emptyBody")} />
      ) : (
        <div ref={board} className="grid gap-4 md:grid-cols-2 xl:grid-cols-6">
          {widgets.map((w, i) => {
            const Widget = WIDGETS[w.id];
            const title = t(`w.${w.id}.title`);
            return (
              <div key={w.id} className={cn("grid min-w-0 content-start gap-2", SPAN[w.size], draft && "rounded-lg border border-dashed border-border-control p-2")}>
                {draft && (
                  <div className="flex flex-wrap items-center gap-1">
                    <span className="me-auto truncate text-sm font-medium">{title}</span>
                    <Button variant="ghost" size="icon" disabled={i === 0} onClick={() => move(i, -1)} aria-label={t("moveUp", { name: title })}><ArrowUpIcon aria-hidden /></Button>
                    <Button variant="ghost" size="icon" disabled={i === widgets.length - 1} onClick={() => move(i, 1)} aria-label={t("moveDown", { name: title })}><ArrowDownIcon aria-hidden /></Button>
                    <Select value={w.size} onChange={(e) => resize(i, e.target.value as Size)} aria-label={t("width", { name: title })} className="h-8 w-32 pointer-coarse:h-11">
                      {SIZES.map((s) => <option key={s} value={s}>{t(`sizes.${s}`)}</option>)}
                    </Select>
                    <Button variant="ghost" size="icon" onClick={() => remove(i)} aria-label={t("removeWidget", { name: title })}><XIcon aria-hidden /></Button>
                  </div>
                )}
                <Widget data={data} />
              </div>
            );
          })}
        </div>
      )}

      {sheet === "filters" && <ScopeSheet scope={scope} lists={{ units, teams, people, jobs, events }} onClose={() => setSheet(null)} onApply={(s) => { setSheet(null); setData(null); setScope(s); }} />}
      {(sheet === "save" || (sheet === "edit" && own)) && (
        <LayoutSheet
          layout={sheet === "edit" ? own : undefined}
          defaultName={own?.mine ? t("copyOf", { name }) : name}
          widgets={widgets}
          teams={myTeams}
          onClose={() => setSheet(null)}
          onDone={async (id) => {
            setSheet(null);
            await reload();
            pick(`v:${id}`);
          }}
        />
      )}
    </div>
  );
}

function LayoutItem({ label, on, onSelect }: { label: string; on: boolean; onSelect: () => void }) {
  return (
    <DropdownMenuItem onSelect={onSelect} aria-current={on || undefined}>
      <CheckIcon aria-hidden className={on ? "" : "invisible"} />
      <span className="truncate">{label}</span>
    </DropdownMenuItem>
  );
}

function LayoutSheet({ layout, defaultName, widgets, teams, onClose, onDone }: { layout?: Layout; defaultName: string; widgets: Widget[]; teams: Option[]; onClose: () => void; onDone: (id: string) => void }) {
  const t = useTranslations("dashboards");
  const [name, setName] = useState(layout?.name ?? defaultName);
  const [team, setTeam] = useState(layout?.shared_team_id ?? "");
  const [pending, setPending] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setPending(true);
    const body = { name: name.trim(), shared_team_id: team || null };
    if (layout) {
      const { error } = await api.PATCH("/dashboards/layouts/{layout_id}", { params: { path: { layout_id: layout.id } }, body });
      setPending(false);
      if (error) return toast.error(t("errors.save"));
      toast.success(t("savedLayout", { name: body.name }));
      return onDone(layout.id);
    }
    const { data } = await api.POST("/dashboards/layouts", { body: { ...body, widgets } });
    setPending(false);
    if (!data) return toast.error(t("errors.save"));
    toast.success(t("savedLayout", { name: data.name }));
    onDone(data.id);
  }
  return (
    <FormSheet open onOpenChange={(v) => !v && onClose()} title={layout ? t("renameShare") : t("saveAsNew")} description={layout ? undefined : t("saveBody")} submitLabel={t("save")} pending={pending} disabled={!name.trim()} onSubmit={submit}>
      <div className="grid gap-1.5">
        <Label htmlFor="layout-name">{t("layoutName")}</Label>
        <Input id="layout-name" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} autoFocus />
      </div>
      {teams.length > 0 && (
        <div className="grid gap-1.5">
          <Label htmlFor="layout-team">{t("shareWith")}</Label>
          <Select id="layout-team" value={team} onChange={(e) => setTeam(e.target.value)} aria-describedby="layout-team-hint">
            <option value="">{t("onlyMe")}</option>
            {teams.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </Select>
          <p id="layout-team-hint" className="text-xs text-muted-foreground">{t("shareHint")}</p>
        </div>
      )}
    </FormSheet>
  );
}

type Lists = { units: Option[]; teams: Option[]; people: Option[]; jobs: Option[]; events: Option[] };

function ScopeSheet({ scope, lists, onClose, onApply }: { scope: Scope; lists: Lists; onClose: () => void; onApply: (s: Scope) => void }) {
  const t = useTranslations("dashboards");
  const [s, setS] = useState(scope);
  const field = (key: keyof Scope, label: string, any: string, list: Option[]) => (
    <div className="grid gap-1.5">
      <Label htmlFor={`ws-${key}`}>{label}</Label>
      <Select id={`ws-${key}`} value={s[key] ?? ""} onChange={(e) => setS({ ...s, [key]: e.target.value || undefined })}>
        <option value="">{any}</option>
        {list.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
      </Select>
    </div>
  );
  return (
    <FormSheet open onOpenChange={(v) => !v && onClose()} title={t("filters")} submitLabel={t("apply")} pending={false} onSubmit={(e) => { e.preventDefault(); onApply(s); }}>
      <div className="grid gap-4">
        {field("bu_id", t("unit"), t("anyUnit"), lists.units)}
        {field("team_id", t("team"), t("anyTeam"), lists.teams)}
        {field("owner_id", t("owner"), t("anyOwner"), lists.people)}
        {field("job_id", t("job"), t("anyJob"), lists.jobs)}
        {field("event_id", t("event"), t("anyEvent"), lists.events)}
      </div>
    </FormSheet>
  );
}
