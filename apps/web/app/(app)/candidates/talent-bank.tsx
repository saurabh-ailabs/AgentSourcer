"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { BookmarkIcon, BookmarkPlusIcon, BriefcaseIcon, ChevronLeftIcon, ChevronRightIcon, DownloadIcon, FolderIcon, FolderMinusIcon, FolderPlusIcon, Loader2Icon, SlidersHorizontalIcon, SparklesIcon, TagIcon, Trash2Icon, UsersIcon, XIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { FormSheet } from "@/components/form-sheet";
import { Cell, DataTable, NoMatch, Row, RowLink, SearchField } from "@/components/list-view";
import { placeLabel } from "@/components/location-fields";
import { MultiPicker, type Option } from "@/components/search-picker";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";

type Filter = Schemas["BankFilter"];
type Page = Schemas["BankPage"];
type Options = Schemas["BankOptions"];
type Origin = Filter["origins"][number];
type Job = Schemas["Job"];
type Parsed = Schemas["ParsedFilter"];
type Saved = Schemas["SavedSearch"];

const PAGE = 50; // the API's page size
const ORIGINS: Origin[] = ["manual", "resume", "excel", "sourcing", "bank", "careers", "job_board", "referral", "api", "ats_import"];
const EMPTY: Filter = { q: "", skill_ids: [], skills_mode: "all", location_ids: [], experience_min: null, experience_max: null, company: "", origins: [], tag_ids: [], pool_ids: [], owner_id: null, added_from: null, added_to: null };
// Labels for the chips of picked skills and places (the filter itself holds only ids).
type Labels = { skills: Option[]; places: Option[] };

// The talent bank (PRD §8.5): everyone in the workspace the member may see, searched and
// filtered on the server, picked in the table and acted on in bulk.
export function TalentBank({ options: initial, jobs, saved: initialSaved, userId }: { options: Options; jobs: Job[]; saved: Saved[]; userId: string }) {
  const t = useTranslations("bank");
  const c = useTranslations("common");
  const o = useTranslations("candidates.origin");
  const locale = useLocale();
  const router = useRouter();
  const [options, setOptions] = useState(initial);
  const [saved, setSaved] = useState(initialSaved);
  const [filter, setFilter] = useState<Filter>(EMPTY);
  const [labels, setLabels] = useState<Labels>({ skills: [], places: [] });
  const [q, setQ] = useState(""); // typed now; becomes filter.q after a pause
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<Page | null>(null);
  const [loaded, setLoaded] = useState(""); // which request the shown page answers
  const [reload, setReload] = useState(0);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [allMatching, setAllMatching] = useState(false);
  const [sheet, setSheet] = useState<"filters" | "job" | "tags" | "pool" | "pools" | "save" | "saved" | null>(null);
  const [describing, setDescribing] = useState(false);
  const day = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" });

  useEffect(() => {
    const timer = setTimeout(() => {
      setFilter((f) => (f.q === q ? f : { ...f, q }));
      setOffset(0);
      setPicked(new Set());
      setAllMatching(false);
    }, 300);
    return () => clearTimeout(timer);
  }, [q]);

  // A new filter starts at the first page with nothing picked.
  const apply = (f: Filter, l: Labels = labels) => {
    setFilter(f);
    setQ(f.q);
    setLabels(l);
    setOffset(0);
    setPicked(new Set());
    setAllMatching(false);
  };

  const request = JSON.stringify([filter, offset, reload]);
  const loading = loaded !== request;
  useEffect(() => {
    let stale = false;
    const [f, off] = JSON.parse(request) as [Filter, number];
    void api.POST("/bank/search", { body: { filter: f, offset: off } }).then(({ data }) => {
      if (stale) return;
      if (data) setPage(data);
      else toast.error(t("errors.generic"));
      setLoaded(request);
    });
    return () => {
      stale = true;
    };
  }, [request, t]);

  const reloadSaved = async () => {
    const { data } = await api.GET("/bank/saved-searches");
    if (data) setSaved(data);
    router.refresh(); // the count on Candidates in the menu
  };

  // Opening a saved search applies its filters and, for an alert, resets its "new" count.
  const openSaved = (x: Saved) => {
    apply({ ...EMPTY, ...x.filter }, { skills: x.skills.map((k) => ({ id: k.id, label: k.label })), places: x.locations.map((p) => ({ id: String(p.id), label: placeLabel(p, locale) })) });
    setSheet(null);
    if (x.new_count) void api.POST("/bank/saved-searches/{view_id}/seen", { params: { path: { view_id: x.id } } }).then(reloadSaved);
  };
  const newTotal = saved.reduce((n, x) => n + (x.new_count ?? 0), 0);
  const onePool = filter.pool_ids.length === 1 ? options.pools.find((p) => p.id === filter.pool_ids[0]) : undefined;

  async function removeFromPool() {
    if (!onePool) return;
    const { data } = await api.POST("/bank/pools/{pool_id}/members/remove", { params: { path: { pool_id: onePool.id } }, body: { ids: [...picked] } });
    if (!data) return toast.error(t("errors.generic"));
    clearPick();
    void refresh();
    toast.success(t("removedFromPool", { count: data.candidate_ids.length, pool: onePool.name }), {
      duration: 10_000,
      action: {
        label: c("undo"),
        onClick: async () => {
          await api.POST("/bank/pools/{pool_id}/members", { params: { path: { pool_id: onePool.id } }, body: { ids: data.candidate_ids, filter: null } });
          void refresh();
        },
      },
    });
  }

  const refresh = async () => {
    setReload((n) => n + 1);
    const { data } = await api.GET("/bank/options");
    if (data) setOptions(data);
  };

  const rows = page?.rows ?? [];
  const total = page?.total ?? 0;
  const pageIds = rows.map((r) => r.id);
  const allOnPage = pageIds.length > 0 && pageIds.every((id) => picked.has(id));
  const count = allMatching ? total : picked.size;
  const selection = allMatching ? { filter, ids: [] } : { ids: [...picked], filter: null };
  const filtered = JSON.stringify({ ...filter, q: "" }) !== JSON.stringify(EMPTY) || filter.q !== "";

  const toggle = (id: string) => {
    setAllMatching(false);
    setPicked((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  };
  const togglePage = () => {
    setAllMatching(false);
    setPicked((s) => {
      const n = new Set(s);
      for (const id of pageIds) {
        if (allOnPage) n.delete(id);
        else n.add(id);
      }
      return n;
    });
  };
  const clearPick = () => {
    setPicked(new Set());
    setAllMatching(false);
  };

  async function exportCsv() {
    const { data, error } = await api.POST("/bank/export", { body: selection, parseAs: "blob" });
    if (error || !data) return toast.error(t("errors.generic"));
    const url = URL.createObjectURL(data as Blob);
    const a = Object.assign(document.createElement("a"), { href: url, download: "candidates.csv" });
    a.click();
    URL.revokeObjectURL(url);
    toast.success(t("exported", { count }));
  }

  const chips = activeChips(filter, labels, options, userId, t, o, (f, l) => apply(f, l));
  const years = (m: number | null | undefined) => (m ? t("years", { count: Math.round(m / 1.2) / 10 }) : "");
  const where = (r: (typeof rows)[number]) => [r.current_title, r.current_company].filter(Boolean).join(" · ");

  return (
    <>
      <div className="sticky top-14 z-10 grid gap-2 border-b bg-background px-4 py-2 md:px-5 xl:px-6">
        <div className="flex flex-wrap items-center gap-2">
          <SearchField label={t("search")} value={q} onChange={setQ} className="min-w-48 flex-1 sm:max-w-sm" />
          <Button variant="secondary" onClick={() => setSheet("filters")} aria-haspopup="dialog">
            <SlidersHorizontalIcon aria-hidden />
            {t("filters")}
            {chips.length > 0 && <span className="rounded-sm bg-surface-subtle px-1.5 text-xs tabular-nums">{chips.length}</span>}
          </Button>
          {saved.length > 0 && (
            <Button variant="ghost" onClick={() => setSheet("saved")} aria-haspopup="dialog">
              <BookmarkIcon aria-hidden />
              {t("savedSearches")}
              {newTotal > 0 && <span className="rounded-sm bg-primary-soft px-1.5 text-xs font-medium tabular-nums text-primary-text">{t("newCount", { count: newTotal })}</span>}
            </Button>
          )}
          {filtered && (
            <Button variant="ghost" onClick={() => setSheet("save")} aria-haspopup="dialog">
              <BookmarkPlusIcon aria-hidden />
              {t("saveSearch")}
            </Button>
          )}
          {options.can_edit && options.pools.length > 0 && (
            <Button variant="ghost" onClick={() => setSheet("pools")} aria-haspopup="dialog">
              <FolderIcon aria-hidden />
              {t("managePools")}
            </Button>
          )}
          {options.ai && (
            <Button variant="ghost" aria-expanded={describing} onClick={() => setDescribing((d) => !d)}>
              <SparklesIcon className="text-ai" aria-hidden />
              {t("describe")}
            </Button>
          )}
        </div>
        {describing && <Describe onApply={(f, l) => { apply(f, l); setDescribing(false); }} />}
        {chips.length > 0 && (
          <ul aria-label={t("activeFilters")} className="flex flex-wrap items-center gap-1.5">
            {chips.map((ch) => (
              <li key={ch.key}>
                <button type="button" onClick={ch.remove} aria-label={t("removeFilter", { name: ch.label })} className="flex h-8 items-center gap-1 rounded-full border bg-surface ps-3 pe-2 text-xs transition-colors duration-(--duration-fast) ease-standard hover:bg-surface-subtle pointer-coarse:h-11">
                  {ch.label}
                  <XIcon className="size-3.5 text-muted-foreground" aria-hidden />
                </button>
              </li>
            ))}
            <li>
              <Button variant="ghost" size="sm" onClick={() => apply(EMPTY, { skills: [], places: [] })}>
                {t("clearAll")}
              </Button>
            </li>
          </ul>
        )}
      </div>

      <div className="grid gap-3 p-4 md:p-5 xl:p-6" aria-busy={loading}>
        {count > 0 && (
          <div role="region" aria-label={t("bulkLabel")} className="sticky bottom-[calc(4rem+env(safe-area-inset-bottom))] z-9 md:bottom-2 order-last flex flex-wrap items-center gap-2 rounded-lg border bg-surface p-2 ps-3 shadow-sm">
            <p className="text-sm font-medium" aria-live="polite">
              {t("selected", { count })}
            </p>
            {!allMatching && allOnPage && total > rows.length && (
              <Button variant="ghost" size="sm" onClick={() => setAllMatching(true)}>
                {t("selectAll", { count: Math.min(total, 500) })}
              </Button>
            )}
            <Button variant="ghost" size="sm" onClick={clearPick}>
              {t("clearSelection")}
            </Button>
            <div className="ms-auto flex flex-wrap gap-2">
              {options.can_edit && (
                <>
                  <Button variant="secondary" size="sm" onClick={() => setSheet("job")}>
                    <BriefcaseIcon aria-hidden />
                    {t("addToJob")}
                  </Button>
                  <Button variant="secondary" size="sm" onClick={() => setSheet("tags")}>
                    <TagIcon aria-hidden />
                    {t("tags")}
                  </Button>
                  <Button variant="secondary" size="sm" onClick={() => setSheet("pool")}>
                    <FolderPlusIcon aria-hidden />
                    {t("addToPool")}
                  </Button>
                  {onePool && !allMatching && (
                    <Button variant="secondary" size="sm" onClick={() => void removeFromPool()}>
                      <FolderMinusIcon aria-hidden />
                      {t("removeFromPool")}
                    </Button>
                  )}
                </>
              )}
              {options.can_export && (
                <Button variant="secondary" size="sm" onClick={() => void exportCsv()}>
                  <DownloadIcon aria-hidden />
                  {t("export")}
                </Button>
              )}
            </div>
          </div>
        )}

        {page === null ? (
          <p className="flex items-center gap-2 py-10 text-sm text-muted-foreground">
            <Loader2Icon className="size-4 animate-spin" aria-hidden />
            {c("loading")}
          </p>
        ) : total === 0 && !filtered ? (
          <EmptyState icon={UsersIcon} title={t("emptyTitle")} body={t("emptyBody")} />
        ) : total === 0 ? (
          <NoMatch>
            {t("noMatch")}{" "}
            <button type="button" className="font-medium text-primary underline-offset-4 hover:underline" onClick={() => apply(EMPTY, { skills: [], places: [] })}>
              {t("clearAll")}
            </button>
          </NoMatch>
        ) : (
          <>
            <div className="flex items-center gap-1">
              <label className="flex min-h-11 cursor-pointer items-center gap-2 pe-2 text-sm">
                <span className="flex size-11 items-center justify-center">
                  <input type="checkbox" checked={allOnPage} onChange={togglePage} className="size-4 accent-primary" />
                </span>
                {t("pickPage")}
              </label>
              <p className="ms-auto text-sm text-muted-foreground" aria-live="polite">
                {t("range", { from: offset + 1, to: offset + rows.length, total })}
              </p>
            </div>
            <div className={loading ? "opacity-60 transition-opacity duration-(--duration-fast)" : undefined}>
              <DataTable
                columns={[
                  { label: t("pickColumn"), className: "w-px sr-only" },
                  { label: t("col.candidate") },
                  { label: t("col.location"), className: "hidden md:table-cell" },
                  { label: t("col.experience"), className: "hidden lg:table-cell w-28" },
                  { label: t("col.tags"), className: "hidden lg:table-cell" },
                  { label: t("col.source"), className: "hidden xl:table-cell" },
                  { label: t("col.added"), className: "hidden xl:table-cell w-32" },
                ]}
              >
                {rows.map((r) => (
                  <Row key={r.id}>
                    <td className="relative z-1 w-px px-1 align-middle">
                      <PickBox label={t("pick", { name: r.full_name })} checked={allMatching || picked.has(r.id)} onChange={() => toggle(r.id)} />
                    </td>
                    <Cell className="ps-1">
                      <RowLink href={`/candidates/${r.id}`}>{r.full_name}</RowLink>
                      <p className="text-xs break-words text-muted-foreground">
                        {where(r)}
                        {r.location && <span className="md:hidden">{where(r) ? " · " : ""}{placeLabel(r.location, locale)}</span>}
                      </p>
                      {r.tags.length > 0 && <Tags tags={r.tags} className="mt-1 lg:hidden" />}
                    </Cell>
                    <Cell className="hidden md:table-cell">{r.location ? placeLabel(r.location, locale) : ""}</Cell>
                    <Cell className="hidden tabular-nums lg:table-cell">{years(r.total_experience_months)}</Cell>
                    <Cell className="hidden lg:table-cell">
                      <Tags tags={r.tags} />
                    </Cell>
                    <Cell className="hidden text-muted-foreground xl:table-cell">
                      {o(r.origin)}
                      <p className="text-xs">{r.owner_name}</p>
                    </Cell>
                    <Cell className="hidden text-muted-foreground xl:table-cell">{day.format(new Date(r.added_at))}</Cell>
                  </Row>
                ))}
              </DataTable>
            </div>
            {total > PAGE && (
              <nav aria-label={t("pages")} className="flex items-center justify-end gap-2">
                <Button variant="secondary" size="sm" disabled={offset === 0 || loading} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
                  <ChevronLeftIcon aria-hidden />
                  {t("previous")}
                </Button>
                <Button variant="secondary" size="sm" disabled={offset + PAGE >= total || loading} onClick={() => setOffset(offset + PAGE)}>
                  {t("next")}
                  <ChevronRightIcon aria-hidden />
                </Button>
              </nav>
            )}
          </>
        )}
      </div>

      {sheet === "filters" && <FiltersSheet filter={filter} labels={labels} options={options} userId={userId} onClose={() => setSheet(null)} onApply={(f, l) => { apply(f, l); setSheet(null); }} />}
      {sheet === "job" && <AddToJobSheet jobs={jobs} selection={selection} count={count} onClose={() => setSheet(null)} onDone={() => { setSheet(null); clearPick(); }} />}
      {sheet === "pool" && <PoolSheet pools={options.pools} selection={selection} count={count} onClose={() => setSheet(null)} onDone={() => { setSheet(null); clearPick(); void refresh(); }} onUndone={() => void refresh()} />}
      {sheet === "pools" && <PoolsSheet pools={options.pools} onClose={() => setSheet(null)} onChanged={() => void refresh()} onDeleted={(id) => filter.pool_ids.includes(id) && apply({ ...filter, pool_ids: filter.pool_ids.filter((x) => x !== id) })} />}
      {sheet === "save" && <SaveSearchSheet filter={filter} teams={options.teams} onClose={() => setSheet(null)} onDone={() => { setSheet(null); void reloadSaved(); }} />}
      {sheet === "saved" && <SavedSheet saved={saved} onOpen={openSaved} onClose={() => setSheet(null)} onChanged={() => void reloadSaved()} />}
      {sheet === "tags" && <TagsSheet tags={options.tags} selection={selection} count={count} onClose={() => setSheet(null)} onDone={() => { setSheet(null); clearPick(); void refresh(); }} onUndone={() => void refresh()} />}
    </>
  );
}

// A 44 px tap target around a native checkbox.
function PickBox({ label, checked, onChange }: { label: string; checked: boolean; onChange: () => void }) {
  return (
    <label className="flex size-11 cursor-pointer items-center justify-center">
      <input type="checkbox" aria-label={label} checked={checked} onChange={onChange} className="size-4 accent-primary" />
    </label>
  );
}

function Tags({ tags, className }: { tags: Schemas["Tag"][]; className?: string }) {
  return (
    <ul className={`flex flex-wrap gap-1 ${className ?? ""}`}>
      {tags.map((tg) => (
        <li key={tg.id} className="flex items-center gap-1 rounded-sm bg-surface-subtle px-1.5 py-0.5 text-xs text-muted-foreground">
          <TagIcon className="size-3" aria-hidden />
          {tg.name}
        </li>
      ))}
    </ul>
  );
}

type T = ReturnType<typeof useTranslations>;

// Each active filter as a chip that removes it.
function activeChips(f: Filter, l: Labels, options: Options, userId: string, t: T, o: T, set: (f: Filter, l: Labels) => void) {
  const out: { key: string; label: string; remove: () => void }[] = [];
  for (const s of l.skills.filter((s) => f.skill_ids.includes(s.id)))
    out.push({ key: `s${s.id}`, label: s.label, remove: () => set({ ...f, skill_ids: f.skill_ids.filter((x) => x !== s.id) }, { ...l, skills: l.skills.filter((x) => x.id !== s.id) }) });
  for (const p of l.places.filter((p) => f.location_ids.includes(Number(p.id))))
    out.push({ key: `p${p.id}`, label: p.label, remove: () => set({ ...f, location_ids: f.location_ids.filter((x) => x !== Number(p.id)) }, { ...l, places: l.places.filter((x) => x.id !== p.id) }) });
  if (f.experience_min != null || f.experience_max != null)
    out.push({ key: "exp", label: t("expChip", { min: f.experience_min ?? 0, max: f.experience_max ?? "∞" }), remove: () => set({ ...f, experience_min: null, experience_max: null }, l) });
  if (f.company) out.push({ key: "co", label: t("companyChip", { name: f.company }), remove: () => set({ ...f, company: "" }, l) });
  for (const x of f.origins) out.push({ key: `o${x}`, label: o(x), remove: () => set({ ...f, origins: f.origins.filter((y) => y !== x) }, l) });
  for (const id of f.tag_ids) {
    const name = options.tags.find((tg) => tg.id === id)?.name ?? "";
    out.push({ key: `t${id}`, label: t("tagChip", { name }), remove: () => set({ ...f, tag_ids: f.tag_ids.filter((y) => y !== id) }, l) });
  }
  for (const id of f.pool_ids) {
    const name = options.pools.find((p) => p.id === id)?.name ?? "";
    out.push({ key: `l${id}`, label: t("poolChip", { name }), remove: () => set({ ...f, pool_ids: f.pool_ids.filter((y) => y !== id) }, l) });
  }
  if (f.owner_id === userId) out.push({ key: "me", label: t("mine"), remove: () => set({ ...f, owner_id: null }, l) });
  if (f.added_from || f.added_to)
    out.push({ key: "dates", label: t("addedChip", { from: f.added_from ?? "…", to: f.added_to ?? "…" }), remove: () => set({ ...f, added_from: null, added_to: null }, l) });
  return out;
}

function FiltersSheet({ filter, labels, options, userId, onClose, onApply }: { filter: Filter; labels: Labels; options: Options; userId: string; onClose: () => void; onApply: (f: Filter, l: Labels) => void }) {
  const t = useTranslations("bank");
  const o = useTranslations("candidates.origin");
  const p = useTranslations("picker");
  const locale = useLocale();
  const [f, setF] = useState(filter);
  const [skills, setSkills] = useState(labels.skills.filter((s) => filter.skill_ids.includes(s.id)));
  const [places, setPlaces] = useState(labels.places.filter((x) => filter.location_ids.includes(Number(x.id))));
  const searchSkills = async (q: string) =>
    ((await api.GET("/skills", { params: { query: { q } } })).data ?? []).map((x) => ({ id: x.id, label: x.label, detail: x.matched ? p("matched", { name: x.matched }) : null }));
  const searchPlaces = async (q: string) =>
    ((await api.GET("/places", { params: { query: { q } } })).data ?? []).map((x) => ({ id: String(x.id), label: placeLabel(x, locale), detail: x.timezone }));
  const num = (v: string) => (v === "" ? null : Math.min(70, Math.max(0, Number(v))));
  const flip = <K,>(list: K[], v: K) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const box = "flex min-h-11 items-center gap-2 text-sm";

  return (
    <FormSheet
      open
      onOpenChange={(v) => !v && onClose()}
      title={t("filters")}
      submitLabel={t("showResults")}
      pending={false}
      onSubmit={(e) => {
        e.preventDefault();
        onApply({ ...f, skill_ids: skills.map((s) => s.id), location_ids: places.map((x) => Number(x.id)) }, { skills, places });
      }}
    >
      <div className="grid gap-2">
        <MultiPicker id="bank-skills" label={t("skills")} placeholder={t("skillsPlaceholder")} values={skills} onChange={setSkills} search={searchSkills} max={20} />
        {skills.length > 1 && (
          <Select aria-label={t("skillsMode")} value={f.skills_mode} onChange={(e) => setF({ ...f, skills_mode: e.target.value as Filter["skills_mode"] })}>
            <option value="all">{t("skillsAll")}</option>
            <option value="any">{t("skillsAny")}</option>
          </Select>
        )}
      </div>
      <MultiPicker id="bank-places" label={t("locations")} placeholder={t("locationsPlaceholder")} values={places} onChange={setPlaces} search={searchPlaces} max={20} />
      <fieldset className="grid gap-1.5">
        <legend className="mb-1.5 text-sm font-medium">{t("experience")}</legend>
        <div className="grid grid-cols-2 gap-3">
          <div className="grid gap-1.5">
            <Label htmlFor="bank-exp-min" className="text-xs text-muted-foreground">{t("min")}</Label>
            <Input id="bank-exp-min" type="number" inputMode="decimal" min={0} max={70} value={f.experience_min ?? ""} onChange={(e) => setF({ ...f, experience_min: num(e.target.value) })} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="bank-exp-max" className="text-xs text-muted-foreground">{t("max")}</Label>
            <Input id="bank-exp-max" type="number" inputMode="decimal" min={0} max={70} value={f.experience_max ?? ""} onChange={(e) => setF({ ...f, experience_max: num(e.target.value) })} />
          </div>
        </div>
      </fieldset>
      <div className="grid gap-1.5">
        <Label htmlFor="bank-company">{t("company")}</Label>
        <Input id="bank-company" maxLength={200} value={f.company} onChange={(e) => setF({ ...f, company: e.target.value })} />
      </div>
      {options.tags.length > 0 && (
        <fieldset>
          <legend className="mb-1 text-sm font-medium">{t("tags")}</legend>
          <div className="grid grid-cols-2 gap-x-3">
            {options.tags.map((tg) => (
              <label key={tg.id} className={box}>
                <input type="checkbox" className="size-4 accent-primary" checked={f.tag_ids.includes(tg.id)} onChange={() => setF({ ...f, tag_ids: flip(f.tag_ids, tg.id) })} />
                <span className="min-w-0 break-words">{tg.name}</span>
                <span className="text-xs tabular-nums text-muted-foreground">{tg.count}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )}
      {options.pools.length > 0 && (
        <fieldset>
          <legend className="mb-1 text-sm font-medium">{t("pools")}</legend>
          <div className="grid grid-cols-2 gap-x-3">
            {options.pools.map((pl) => (
              <label key={pl.id} className={box}>
                <input type="checkbox" className="size-4 accent-primary" checked={f.pool_ids.includes(pl.id)} onChange={() => setF({ ...f, pool_ids: flip(f.pool_ids, pl.id) })} />
                <span className="min-w-0 break-words">{pl.name}</span>
                <span className="text-xs tabular-nums text-muted-foreground">{pl.count}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )}
      <fieldset>
        <legend className="mb-1 text-sm font-medium">{t("source")}</legend>
        <div className="grid grid-cols-2 gap-x-3">
          {ORIGINS.map((x) => (
            <label key={x} className={box}>
              <input type="checkbox" className="size-4 accent-primary" checked={f.origins.includes(x)} onChange={() => setF({ ...f, origins: flip(f.origins, x) })} />
              {o(x)}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset className="grid gap-1.5">
        <legend className="mb-1.5 text-sm font-medium">{t("added")}</legend>
        <label className={box}>
          <input type="checkbox" className="size-4 accent-primary" checked={f.owner_id === userId} onChange={(e) => setF({ ...f, owner_id: e.target.checked ? userId : null })} />
          {t("mine")}
        </label>
        <div className="grid grid-cols-2 gap-3">
          <div className="grid gap-1.5">
            <Label htmlFor="bank-from" className="text-xs text-muted-foreground">{t("from")}</Label>
            <Input id="bank-from" type="date" value={f.added_from ?? ""} onChange={(e) => setF({ ...f, added_from: e.target.value || null })} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="bank-to" className="text-xs text-muted-foreground">{t("to")}</Label>
            <Input id="bank-to" type="date" value={f.added_to ?? ""} onChange={(e) => setF({ ...f, added_to: e.target.value || null })} />
          </div>
        </div>
      </fieldset>
    </FormSheet>
  );
}

// A sentence becomes filters through one small AI call; the user sees them before they apply.
function Describe({ onApply }: { onApply: (f: Filter, l: Labels) => void }) {
  const t = useTranslations("bank");
  const locale = useLocale();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [parsed, setParsed] = useState<Parsed | null>(null);

  async function run(e: React.FormEvent) {
    e.preventDefault();
    if (text.trim().length < 3) return;
    setBusy(true);
    const { data, error } = await api.POST("/bank/parse-filter", { body: { text: text.trim() } });
    setBusy(false);
    if (data) return setParsed(data);
    const code = (error as { detail?: unknown } | undefined)?.detail;
    toast.error(t(code === "ai_budget" || code === "ai_no_key" ? "errors.aiUnavailable" : "errors.aiFailed"));
  }

  const f = parsed?.filter;
  const parts = f
    ? [
        f.q && t("keywordsChip", { words: f.q }),
        ...parsed.skills.map((s) => s.label),
        ...parsed.locations.map((x) => placeLabel(x, locale)),
        (f.experience_min != null || f.experience_max != null) && t("expChip", { min: f.experience_min ?? 0, max: f.experience_max ?? "∞" }),
        f.company && t("companyChip", { name: f.company }),
      ].filter((x): x is string => !!x)
    : [];

  return (
    <div className="grid gap-2 rounded-lg border border-ai/30 bg-ai-soft p-3">
      <form onSubmit={run} className="flex flex-wrap items-end gap-2">
        <div className="grid min-w-60 flex-1 gap-1.5">
          <Label htmlFor="bank-describe">{t("describeLabel")}</Label>
          <Input id="bank-describe" maxLength={500} placeholder={t("describePlaceholder")} value={text} onChange={(e) => { setText(e.target.value); setParsed(null); }} aria-describedby="bank-describe-hint" />
        </div>
        <Button type="submit" variant="ai" disabled={busy || text.trim().length < 3}>
          {busy ? <Loader2Icon className="animate-spin" aria-hidden /> : <SparklesIcon aria-hidden />}
          {t("describeRun")}
        </Button>
      </form>
      <p id="bank-describe-hint" className="text-xs text-muted-foreground">{t("describeHint")}</p>
      {parsed && f && (
        <div className="grid gap-2 border-t border-ai/20 pt-2" aria-live="polite">
          {parts.length > 0 ? (
            <>
              <p className="text-sm font-medium">{t("describeFound")}</p>
              <ul className="flex flex-wrap gap-1.5">
                {parts.map((x) => (
                  <li key={x} className="rounded-full border bg-surface px-3 py-1 text-xs">{x}</li>
                ))}
              </ul>
            </>
          ) : (
            <p className="text-sm">{t("describeNothing")}</p>
          )}
          {parsed.unmatched.length > 0 && <p className="text-xs text-muted-foreground">{t("describeUnmatched", { list: parsed.unmatched.join(", ") })}</p>}
          {parsed.ignored.length > 0 && <p className="text-xs text-muted-foreground">{t("describeIgnored", { list: parsed.ignored.join(", ") })}</p>}
          <div className="flex gap-2">
            <Button size="sm" disabled={parts.length === 0} onClick={() => onApply({ ...EMPTY, ...f }, { skills: parsed.skills.map((s) => ({ id: s.id, label: s.label })), places: parsed.locations.map((x) => ({ id: String(x.id), label: placeLabel(x, locale) })) })}>
              {t("describeApply")}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setParsed(null)}>
              {t("describeDiscard")}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

type Selection = Schemas["BankSelection"];

function AddToJobSheet({ jobs, selection, count, onClose, onDone }: { jobs: Job[]; selection: Selection; count: number; onClose: () => void; onDone: () => void }) {
  const t = useTranslations("bank");
  const c = useTranslations("common");
  const open = jobs.filter((j) => !j.status.startsWith("closed"));
  const [jobId, setJobId] = useState(open[0]?.id ?? "");
  const [pending, setPending] = useState(false);
  const title = (id: string) => open.find((j) => j.id === id)?.title ?? "";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!jobId) return;
    setPending(true);
    const { data, error } = await api.POST("/bank/add-to-job", { body: { ...selection, job_id: jobId } });
    setPending(false);
    if (!data) {
      const code = (error as { detail?: unknown } | undefined)?.detail;
      return toast.error(t(code === "job_closed" ? "errors.jobClosed" : "errors.generic"));
    }
    onDone();
    const msg = t("addedToJob", { count: data.added, job: title(jobId) }) + (data.already ? ` ${t("alreadyInJob", { count: data.already })}` : "");
    toast.success(msg, {
      duration: 10_000,
      action: data.added
        ? {
            label: c("undo"),
            onClick: async () => {
              const r = await api.POST("/bank/add-to-job/undo", { body: { entry_ids: data.entry_ids } });
              if (r.data) toast.success(t("addUndone", { count: r.data.count }));
            },
          }
        : undefined,
    });
  }

  return (
    <FormSheet open onOpenChange={(v) => !v && onClose()} title={t("addToJobTitle", { count })} description={t("addToJobBody")} submitLabel={t("addToJob")} pending={pending} disabled={!jobId} onSubmit={submit}>
      {open.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("noOpenJobs")}</p>
      ) : (
        <div className="grid gap-1.5">
          <Label htmlFor="bank-job">{t("job")}</Label>
          <Select id="bank-job" value={jobId} onChange={(e) => setJobId(e.target.value)}>
            {open.map((j) => (
              <option key={j.id} value={j.id}>
                {j.title}
              </option>
            ))}
          </Select>
        </div>
      )}
    </FormSheet>
  );
}

function TagsSheet({ tags, selection, count, onClose, onDone, onUndone }: { tags: Schemas["TagCount"][]; selection: Selection; count: number; onClose: () => void; onDone: () => void; onUndone: () => void }) {
  const t = useTranslations("bank");
  const c = useTranslations("common");
  const [add, setAdd] = useState("");
  const [remove, setRemove] = useState<string[]>([]);
  const [pending, setPending] = useState(false);
  const names = add.split(",").map((x) => x.trim()).filter(Boolean).slice(0, 10);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setPending(true);
    const { data } = await api.POST("/bank/tags", { body: { ...selection, add: names, remove } });
    setPending(false);
    if (!data) return toast.error(t("errors.generic"));
    onDone();
    toast.success(t("tagged", { added: data.added.length, removed: data.removed.length }), {
      duration: 10_000,
      action: {
        label: c("undo"),
        onClick: async () => {
          await api.POST("/bank/tags/undo", { body: data });
          onUndone();
        },
      },
    });
  }

  return (
    <FormSheet open onOpenChange={(v) => !v && onClose()} title={t("tagsTitle", { count })} submitLabel={t("tagsSave")} pending={pending} disabled={names.length === 0 && remove.length === 0} onSubmit={submit}>
      <div className="grid gap-1.5">
        <Label htmlFor="bank-tag-add">{t("tagsAdd")}</Label>
        <Input id="bank-tag-add" list="bank-tag-names" maxLength={420} placeholder={t("tagsAddPlaceholder")} value={add} onChange={(e) => setAdd(e.target.value)} aria-describedby="bank-tag-hint" />
        <datalist id="bank-tag-names">
          {tags.map((tg) => (
            <option key={tg.id} value={tg.name} />
          ))}
        </datalist>
        <p id="bank-tag-hint" className="text-xs text-muted-foreground">{t("tagsAddHint")}</p>
      </div>
      {tags.length > 0 && (
        <fieldset>
          <legend className="mb-1 text-sm font-medium">{t("tagsRemove")}</legend>
          <div className="grid grid-cols-2 gap-x-3">
            {tags.map((tg) => (
              <label key={tg.id} className="flex min-h-11 items-center gap-2 text-sm">
                <input type="checkbox" className="size-4 accent-primary" checked={remove.includes(tg.id)} onChange={() => setRemove((r) => (r.includes(tg.id) ? r.filter((x) => x !== tg.id) : [...r, tg.id]))} />
                <span className="min-w-0 break-words">{tg.name}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )}
    </FormSheet>
  );
}

function PoolSheet({ pools, selection, count, onClose, onDone, onUndone }: { pools: Schemas["Pool"][]; selection: Selection; count: number; onClose: () => void; onDone: () => void; onUndone: () => void }) {
  const t = useTranslations("bank");
  const c = useTranslations("common");
  const [name, setName] = useState(pools[0]?.name ?? "");
  const [pending, setPending] = useState(false);
  const clean = name.trim().replace(/\s+/g, " ");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!clean) return;
    setPending(true);
    let pool = pools.find((p) => p.name.toLowerCase() === clean.toLowerCase());
    if (!pool) {
      const made = await api.POST("/bank/pools", { body: { name: clean } });
      pool = made.data;
    }
    const added = pool && (await api.POST("/bank/pools/{pool_id}/members", { params: { path: { pool_id: pool.id } }, body: selection })).data;
    setPending(false);
    if (!pool || !added) return toast.error(t("errors.generic"));
    onDone();
    const target = pool;
    const msg = t("addedToPool", { count: added.candidate_ids.length, pool: target.name }) + (added.already ? ` ${t("alreadyInPool", { count: added.already })}` : "");
    toast.success(msg, {
      duration: 10_000,
      action: added.candidate_ids.length
        ? {
            label: c("undo"),
            onClick: async () => {
              await api.POST("/bank/pools/{pool_id}/members/remove", { params: { path: { pool_id: target.id } }, body: { ids: added.candidate_ids } });
              onUndone();
            },
          }
        : undefined,
    });
  }

  return (
    <FormSheet open onOpenChange={(v) => !v && onClose()} title={t("poolTitle", { count })} submitLabel={t("addToPool")} pending={pending} disabled={!clean} onSubmit={submit}>
      <div className="grid gap-1.5">
        <Label htmlFor="bank-pool">{t("poolName")}</Label>
        <Input id="bank-pool" list="bank-pool-names" maxLength={80} placeholder={t("poolPlaceholder")} value={name} onChange={(e) => setName(e.target.value)} aria-describedby="bank-pool-hint" />
        <datalist id="bank-pool-names">
          {pools.map((p) => (
            <option key={p.id} value={p.name} />
          ))}
        </datalist>
        <p id="bank-pool-hint" className="text-xs text-muted-foreground">{t("poolHint")}</p>
      </div>
    </FormSheet>
  );
}

function SaveSearchSheet({ filter, teams, onClose, onDone }: { filter: Filter; teams: Schemas["TeamRef"][]; onClose: () => void; onDone: () => void }) {
  const t = useTranslations("bank");
  const [name, setName] = useState(filter.q);
  const [alert, setAlert] = useState(true);
  const [team, setTeam] = useState("");
  const [pending, setPending] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setPending(true);
    const { data } = await api.POST("/bank/saved-searches", { body: { name: name.trim(), filter, alert_enabled: alert, shared_team_id: team || null } });
    setPending(false);
    if (!data) return toast.error(t("errors.generic"));
    onDone();
    toast.success(t("savedSearch", { name: data.name }));
  }

  return (
    <FormSheet open onOpenChange={(v) => !v && onClose()} title={t("saveTitle")} description={t("saveBody")} submitLabel={t("saveSearch")} pending={pending} disabled={!name.trim()} onSubmit={submit}>
      <div className="grid gap-1.5">
        <Label htmlFor="bank-save-name">{t("saveName")}</Label>
        <Input id="bank-save-name" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} autoFocus />
      </div>
      <div className="grid gap-1">
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <input type="checkbox" className="size-4 accent-primary" checked={alert} onChange={(e) => setAlert(e.target.checked)} aria-describedby="bank-save-alert-hint" />
          {t("saveAlert")}
        </label>
        <p id="bank-save-alert-hint" className="text-xs text-muted-foreground">{t("saveAlertHint")}</p>
      </div>
      {teams.length > 0 && (
        <div className="grid gap-1.5">
          <Label htmlFor="bank-save-team">{t("saveShare")}</Label>
          <Select id="bank-save-team" value={team} onChange={(e) => setTeam(e.target.value)}>
            <option value="">{t("saveOnlyMe")}</option>
            {teams.map((tm) => (
              <option key={tm.id} value={tm.id}>
                {tm.name}
              </option>
            ))}
          </Select>
        </div>
      )}
    </FormSheet>
  );
}

function SavedSheet({ saved, onOpen, onClose, onChanged }: { saved: Saved[]; onOpen: (x: Saved) => void; onClose: () => void; onChanged: () => void }) {
  const t = useTranslations("bank");
  const c = useTranslations("common");

  async function setAlert(x: Saved, on: boolean) {
    const { error } = await api.PATCH("/bank/saved-searches/{view_id}", { params: { path: { view_id: x.id } }, body: { alert_enabled: on } });
    if (error) return toast.error(t("errors.generic"));
    onChanged();
  }

  async function remove(x: Saved) {
    const { error } = await api.DELETE("/bank/saved-searches/{view_id}", { params: { path: { view_id: x.id } } });
    if (error) return toast.error(t("errors.generic"));
    onClose(); // the open sheet would block the toast's Undo
    onChanged();
    toast.success(t("searchDeleted", { name: x.name }), {
      duration: 10_000,
      action: {
        label: c("undo"),
        onClick: async () => {
          await api.POST("/bank/saved-searches", { body: { name: x.name, filter: x.filter, alert_enabled: x.alert_enabled, shared_team_id: x.shared_team_id } });
          onChanged();
        },
      },
    });
  }

  return (
    <FormSheet open onOpenChange={(v) => !v && onClose()} title={t("savedTitle")} description={t("savedBody")} submitLabel={t("done")} pending={false} hideCancel onSubmit={(e) => { e.preventDefault(); onClose(); }}>
      <ul className="grid divide-y rounded-lg border">
        {saved.map((x) => (
          <li key={x.id} className="flex flex-wrap items-center gap-x-2 gap-y-1 p-2 ps-3">
            <button type="button" onClick={() => onOpen(x)} className="flex min-h-11 min-w-0 flex-1 flex-col items-start justify-center text-start">
              <span className="flex items-center gap-2 text-sm font-medium break-words text-primary-text">
                {x.name}
                {(x.new_count ?? 0) > 0 && <span className="rounded-sm bg-primary-soft px-1.5 text-xs tabular-nums">{t("newCount", { count: x.new_count ?? 0 })}</span>}
              </span>
              {!x.mine && <span className="text-xs text-muted-foreground">{t("sharedBy", { name: x.owner_name })}</span>}
            </button>
            {x.mine && (
              <>
                <label className="flex min-h-11 items-center gap-2 text-xs text-muted-foreground">
                  <input type="checkbox" className="size-4 accent-primary" checked={x.alert_enabled} onChange={(e) => void setAlert(x, e.target.checked)} aria-label={t("alertFor", { name: x.name })} />
                  <span aria-hidden>{t("alertOn")}</span>
                </label>
                <Button type="button" variant="ghost" size="icon" onClick={() => void remove(x)} aria-label={t("deleteSearch", { name: x.name })}>
                  <Trash2Icon aria-hidden />
                </Button>
              </>
            )}
          </li>
        ))}
      </ul>
    </FormSheet>
  );
}

// Rename or delete pools; deleting keeps the candidates and can be undone.
function PoolsSheet({ pools, onClose, onChanged, onDeleted }: { pools: Schemas["Pool"][]; onClose: () => void; onChanged: () => void; onDeleted: (id: string) => void }) {
  const t = useTranslations("bank");
  const c = useTranslations("common");

  async function rename(pool: Schemas["Pool"], input: HTMLInputElement) {
    const name = input.value.trim().replace(/\s+/g, " ");
    if (!name || name === pool.name) {
      input.value = pool.name;
      return;
    }
    const { error } = await api.PATCH("/bank/pools/{pool_id}", { params: { path: { pool_id: pool.id } }, body: { name } });
    if (error) {
      input.value = pool.name;
      return toast.error(t((error as { detail?: unknown }).detail === "name_taken" ? "errors.nameTaken" : "errors.generic"));
    }
    onChanged();
    toast.success(t("poolRenamed", { name }));
  }

  async function remove(pool: Schemas["Pool"]) {
    const { data } = await api.DELETE("/bank/pools/{pool_id}", { params: { path: { pool_id: pool.id } } });
    if (!data) return toast.error(t("errors.generic"));
    onClose(); // the open sheet would block the toast's Undo
    onDeleted(pool.id);
    onChanged();
    toast.success(t("poolDeleted", { name: pool.name }), {
      duration: 10_000,
      action: {
        label: c("undo"),
        onClick: async () => {
          const made = (await api.POST("/bank/pools", { body: { name: pool.name } })).data;
          if (made && data.candidate_ids.length) await api.POST("/bank/pools/{pool_id}/members", { params: { path: { pool_id: made.id } }, body: { ids: data.candidate_ids, filter: null } });
          onChanged();
        },
      },
    });
  }

  return (
    <FormSheet open onOpenChange={(v) => !v && onClose()} title={t("poolsTitle")} description={t("poolsBody")} submitLabel={t("done")} pending={false} hideCancel onSubmit={(e) => { e.preventDefault(); onClose(); }}>
      {pools.length === 0 ? null : (
        <ul className="grid divide-y rounded-lg border">
          {pools.map((pool) => (
            <li key={pool.id} className="flex items-center gap-2 p-2">
              <Input
                key={pool.name}
                aria-label={t("renamePool", { name: pool.name })}
                defaultValue={pool.name}
                maxLength={80}
                className="min-w-0 flex-1"
                onBlur={(e) => void rename(pool, e.currentTarget)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    e.currentTarget.blur();
                  }
                }}
              />
              <span className="shrink-0 text-xs tabular-nums text-muted-foreground">{t("poolMembers", { count: pool.count })}</span>
              <Button type="button" variant="ghost" size="icon" onClick={() => void remove(pool)} aria-label={t("deletePool", { name: pool.name })}>
                <Trash2Icon aria-hidden />
              </Button>
            </li>
          ))}
        </ul>
      )}
    </FormSheet>
  );
}
