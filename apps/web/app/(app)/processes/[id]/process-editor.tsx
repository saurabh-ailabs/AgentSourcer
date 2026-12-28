"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import {
  ArrowDownIcon,
  ArrowLeftIcon,
  ArrowUpIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  BriefcaseIcon,
  GripVerticalIcon,
  Loader2Icon,
  PlusIcon,
  Trash2Icon,
} from "lucide-react";
import type { Schemas } from "api-client";
import { cn } from "cn";
import { EmptyState } from "@/components/empty-state";
import { Field } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { SharingFields, type Sharing } from "@/components/sharing-fields";
import { useSortable } from "@dnd-kit/sortable";
import { dragStyle, SortableList } from "@/components/sortable-list";
import { STAGE_CLASSES, STAGE_COLORS, StageChip } from "@/components/stage-chip";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import { useRun } from "@/lib/use-run";
import { JobList } from "../../jobs/job-list";
import { ProcessStatusBadge } from "../process-list";

type Process = Schemas["Process"];
export type HistoryItem = Schemas["HistoryEntry"] & { when: string }; // `when` is formatted on the server
type StageIn = Schemas["StageIn"];
type StatusIn = Schemas["StatusIn"];
// Editor rows carry a stable key for dragging and React; the API never sees it.
type DStatus = StatusIn & { key: string };
type DStage = Omit<StageIn, "statuses"> & { key: string; statuses: DStatus[] };
type Draft = { name: string; description: string; sharing: Sharing; stages: DStage[] };
// A saved process, or a new draft from a template (no ids yet).
type Source = Omit<Schemas["ProcessIn"], "stages"> & {
  stages: (Omit<StageIn, "statuses"> & { id?: string; statuses: (StatusIn & { id?: string })[] })[];
};

const TYPES: StageIn["type"][] = ["sourced", "screening", "assessment", "interview", "offer", "hired", "rejected", "custom"];
const CATEGORIES: StatusIn["category"][] = ["not_started", "in_progress", "completed", "failed_dropped"];

// New rows get index-based keys so server and browser render the same ids.
const fromProcess = (p: Source): Draft => ({
  name: p.name,
  description: p.description ?? "",
  sharing: { visibility: p.visibility, bu_id: p.bu_id ?? null, team_id: p.team_id ?? null },
  stages: p.stages.map((s, i) => ({
    ...s,
    sla_days: s.sla_days ?? null,
    key: s.id ?? `n${i}`,
    statuses: s.statuses.map((x, j) => ({ ...x, key: x.id ?? `n${i}-${j}` })),
  })),
});

const toBody = (d: Draft): Schemas["ProcessIn"] => ({
  name: d.name.trim(),
  description: d.description.trim() || null,
  ...d.sharing,
  stages: d.stages.map((s) => ({
    name: s.name.trim(),
    type: s.type,
    color: s.color,
    sla_days: s.sla_days,
    statuses: s.statuses.map((x) => ({ name: x.name.trim(), category: x.category, is_default: x.is_default })),
  })),
});

const move = <T,>(list: T[], from: number, to: number) => {
  const next = [...list];
  next.splice(to, 0, ...next.splice(from, 1));
  return next;
};

export function ProcessEditor({
  process,
  start,
  history = [],
  jobs = [],
  units,
  teams,
}: {
  process: Process | null; // null: a new draft, created on the first save
  start: Source;
  history?: HistoryItem[];
  jobs?: Schemas["Job"][];
  units: Schemas["BusinessUnit"][];
  teams: Schemas["Team"][];
}) {
  const t = useTranslations("processes");
  const e = useTranslations("settings.errors");
  const router = useRouter();
  const isNew = process === null;
  const [base, setBase] = useState<Source>(start);
  const [draft, setDraft] = useState(() => fromProcess(start));
  const [version, setVersion] = useState(process?.version ?? 0);
  const [open, setOpen] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [tab, setTab] = useState<"setup" | "jobs" | "history">("setup");
  const { run, pending: restoring } = useRun();
  const archived = !isNew && process.status === "archived";
  const readOnly = !isNew && (!process.can_edit || archived);
  const dirty = useMemo(() => isNew || JSON.stringify(toBody(draft)) !== JSON.stringify(toBody(fromProcess(base))), [isNew, draft, base]);

  // Leaving with unsaved changes asks first.
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const setStages = (stages: DStage[]) => setDraft((d) => ({ ...d, stages }));
  const setStage = (key: string, change: Partial<DStage>) =>
    setStages(draft.stages.map((s) => (s.key === key ? { ...s, ...change } : s)));

  function addStage() {
    const key = crypto.randomUUID();
    setStages([
      ...draft.stages,
      {
        key,
        name: t("newStage"),
        type: "custom",
        color: STAGE_COLORS[draft.stages.length % STAGE_COLORS.length],
        sla_days: null,
        statuses: [{ key: crypto.randomUUID(), name: t("newStatus"), category: "not_started", is_default: true }],
      },
    ]);
    setOpen((o) => [...o, key]);
  }

  async function save() {
    const body = toBody(draft);
    if (!body.name || body.stages.some((s) => !s.name || s.statuses.some((x) => !x.name))) {
      return toast.error(t("invalid"));
    }
    setSaving(true);
    if (isNew) {
      const { data, response } = await api.POST("/processes", { body });
      setSaving(false);
      if (!data) return toast.error(response.status === 403 ? e("forbidden") : t("invalid"));
      toast.success(t("created", { name: data.name }));
      return router.replace(`/processes/${data.id}`);
    }
    const { data } = await api.PUT("/processes/{process_id}", { params: { path: { process_id: process.id } }, body });
    setSaving(false);
    if (!data) return toast.error(t("invalid"));
    toast.success(data.version !== version ? t("savedVersion", { version: data.version }) : t("saved"));
    setVersion(data.version);
    setBase(data);
    setDraft(fromProcess(data));
    router.refresh();
  }

  return (
    <>
      <PageHeader title={draft.name || t("newTitle")} />
      <div className="mx-auto grid w-full max-w-3xl gap-6 p-4 md:p-5 xl:p-6">
        <Link href="/processes" className="inline-flex min-h-11 w-fit items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
          <ArrowLeftIcon className="size-4" aria-hidden />
          {t("back")}
        </Link>
        {!isNew && (
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <ProcessStatusBadge status={process.status} />
            <span>{t("version", { version })}</span>
            <span aria-hidden>·</span>
            <span>{t("jobCount", { count: process.job_count })}</span>
          </div>
        )}
        {archived ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border bg-surface-subtle p-3">
            <p className="text-sm text-muted-foreground">{t("archivedBanner")}</p>
            {process.can_edit && (
              <Button
                variant="secondary"
                size="sm"
                disabled={restoring}
                onClick={async () => {
                  const err = await run(() => api.POST("/processes/{process_id}/restore", { params: { path: { process_id: process.id } } }));
                  if (err) toast.error(err);
                  else toast.success(t("restored", { name: process.name }));
                }}
              >
                {t("restore")}
              </Button>
            )}
          </div>
        ) : (
          readOnly && <p className="rounded-md border bg-surface-subtle p-3 text-sm text-muted-foreground">{t("readOnly")}</p>
        )}
        {isNew && <p className="rounded-md border bg-surface-subtle p-3 text-sm text-muted-foreground">{t("notSavedYet")}</p>}

        {!isNew && (
          <div role="tablist" aria-label={t("tabs.label")} className="-mb-2 flex gap-6 overflow-x-auto border-b">
            {(["setup", "jobs", "history"] as const).map((key) => (
              <button
                key={key}
                type="button"
                role="tab"
                id={`tab-${key}`}
                aria-selected={tab === key}
                aria-controls={`panel-${key}`}
                onClick={() => setTab(key)}
                className="flex h-11 shrink-0 items-center gap-1.5 border-b-2 border-transparent text-sm text-muted-foreground transition-colors duration-(--duration-fast) ease-standard hover:text-foreground focus-visible:ring-3 focus-visible:ring-primary/15 focus-visible:outline-none aria-selected:border-primary aria-selected:font-medium aria-selected:text-foreground"
              >
                {t(`tabs.${key}`)}
                {key === "jobs" && <span className="rounded-sm bg-surface-subtle px-1.5 text-xs tabular-nums text-muted-foreground">{process.job_count}</span>}
              </button>
            ))}
          </div>
        )}

        {tab === "jobs" && (
          <div role="tabpanel" id="panel-jobs" aria-labelledby="tab-jobs">
            {/* Only jobs this person can see; the count above includes every job. */}
            {jobs.length ? <JobList jobs={jobs} canCreate={false} filters={false} /> : <EmptyState icon={BriefcaseIcon} title={t("jobsEmptyTitle")} body={t("jobsEmptyBody")} />}
          </div>
        )}
        {tab === "history" && (
          <div role="tabpanel" id="panel-history" aria-labelledby="tab-history">
            <HistoryList items={history} />
          </div>
        )}
        <div role={isNew ? undefined : "tabpanel"} id="panel-setup" aria-labelledby={isNew ? undefined : "tab-setup"} hidden={tab !== "setup"} className="grid gap-6">

        <section className="grid gap-4 rounded-lg border bg-surface p-4 md:p-5" aria-labelledby="details">
          <h2 id="details" className="text-base font-semibold">
            {t("details")}
          </h2>
          <Field id="process-name" label={t("name")} maxLength={120} disabled={readOnly} value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
          <div className="grid gap-1.5">
            <Label htmlFor="process-description">{t("description")}</Label>
            <textarea
              id="process-description"
              rows={2}
              maxLength={1000}
              disabled={readOnly}
              placeholder={t("descriptionPlaceholder")}
              value={draft.description}
              onChange={(e) => setDraft({ ...draft, description: e.target.value })}
              className="min-h-16 w-full rounded-md border border-input bg-surface px-3 py-2 text-sm outline-none placeholder:text-subtle-foreground focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-primary/15 disabled:opacity-50 pointer-coarse:text-base"
            />
          </div>
          <SharingFields value={draft.sharing} onChange={(sharing) => setDraft({ ...draft, sharing })} units={units} teams={teams} disabled={readOnly} />
        </section>

        <section className="grid gap-3" aria-labelledby="preview">
          <h2 id="preview" className="text-base font-semibold">
            {t("preview")}
          </h2>
          <ol className="flex flex-wrap items-center gap-1.5 rounded-lg border bg-surface p-3">
            {draft.stages.map((s, i) => (
              <li key={s.key} className="flex items-center gap-1.5">
                {i > 0 && <ChevronRightIcon className="size-3.5 text-subtle-foreground" aria-hidden />}
                <StageChip name={s.name || "…"} color={s.color} />
              </li>
            ))}
          </ol>
        </section>

        <section className="grid gap-3" aria-labelledby="stages">
          <div>
            <h2 id="stages" className="text-base font-semibold">
              {t("stages")}
            </h2>
            {!readOnly && <p className="mt-1 text-sm text-muted-foreground">{t("stagesHint")}</p>}
          </div>
          <SortableList items={draft.stages} nameOf={(s) => s.name} onReorder={setStages}>
            <ol className="grid gap-2">
              {draft.stages.map((s, i) => (
                <StageCard
                  key={s.key}
                  stage={s}
                  index={i}
                  count={draft.stages.length}
                  open={open.includes(s.key)}
                  readOnly={readOnly}
                  onToggle={() => setOpen((o) => (o.includes(s.key) ? o.filter((k) => k !== s.key) : [...o, s.key]))}
                  onChange={(change) => setStage(s.key, change)}
                  onMove={(to) => setStages(move(draft.stages, i, to))}
                  onRemove={() => setStages(draft.stages.filter((x) => x.key !== s.key))}
                />
              ))}
            </ol>
          </SortableList>
          {!readOnly && draft.stages.length < 30 && (
            <Button variant="secondary" className="w-fit" onClick={addStage}>
              <PlusIcon aria-hidden />
              {t("addStage")}
            </Button>
          )}
        </section>
        </div>
      </div>

      {!readOnly && (
        // Sticky inside the content column: sits above the phone tab bar, beside the sidebar.
        <div className="sticky bottom-[calc(3.5rem+env(safe-area-inset-bottom))] z-20 mt-auto border-t bg-background/95 backdrop-blur md:bottom-0">
          <div className="mx-auto flex w-full max-w-3xl items-center justify-end gap-2 p-3 md:px-5">
            {dirty && <p className="me-auto text-sm text-muted-foreground" role="status">{isNew ? t("notCreated") : t("unsaved")}</p>}
            {isNew ? (
              <Button variant="ghost" asChild>
                <Link href="/processes">{t("cancel")}</Link>
              </Button>
            ) : (
              <Button variant="ghost" disabled={!dirty || saving} onClick={() => setDraft(fromProcess(base))}>
                {t("discard")}
              </Button>
            )}
            <Button disabled={!dirty || saving} onClick={() => void save()}>
              {saving && <Loader2Icon className="animate-spin" aria-hidden />}
              {isNew ? t("create") : t("save")}
            </Button>
          </div>
        </div>
      )}
    </>
  );
}

function HistoryList({ items }: { items: HistoryItem[] }) {
  const t = useTranslations("processes.history");
  if (items.length === 0) return <p className="text-sm text-muted-foreground">{t("empty")}</p>;
  return (
    <ol className="grid gap-0">
      {items.map((e, i) => (
        <li key={i} className="relative grid gap-1 border-s ps-5 pb-5 last:pb-0">
          <span aria-hidden className="absolute -start-1.5 top-1 size-3 rounded-full border-2 border-background bg-border" />
          <p className="text-sm">
            <span className="font-medium">{t(`action.${e.action}`, { actor: e.actor_name || t("someone") })}</span>
            {e.version !== null && <span className="text-muted-foreground"> · {t("version", { version: e.version })}</span>}
          </p>
          <time className="text-xs text-muted-foreground" dateTime={e.at}>
            {e.when}
          </time>
          {(e.fields.length > 0 || e.changes.length > 0) && (
            <ul className="mt-1 grid gap-0.5 text-sm text-muted-foreground">
              {e.fields.map((f) => (
                <li key={f}>{t(`field.${f}`)}</li>
              ))}
              {e.changes.map((c, j) => (
                <li key={j}>{t(`change.${c.kind}`, { stage: c.stage ?? "" })}</li>
              ))}
            </ul>
          )}
        </li>
      ))}
    </ol>
  );
}

function MoveButtons({ name, index, count, onMove }: { name: string; index: number; count: number; onMove: (to: number) => void }) {
  const t = useTranslations("processes");
  return (
    <>
      <Button variant="ghost" size="icon" aria-label={t("moveUp", { name })} disabled={index === 0} onClick={() => onMove(index - 1)}>
        <ArrowUpIcon aria-hidden />
      </Button>
      <Button variant="ghost" size="icon" aria-label={t("moveDown", { name })} disabled={index === count - 1} onClick={() => onMove(index + 1)}>
        <ArrowDownIcon aria-hidden />
      </Button>
    </>
  );
}

function StageCard({
  stage,
  index,
  count,
  open,
  readOnly,
  onToggle,
  onChange,
  onMove,
  onRemove,
}: {
  stage: DStage;
  index: number;
  count: number;
  open: boolean;
  readOnly: boolean;
  onToggle: () => void;
  onChange: (change: Partial<DStage>) => void;
  onMove: (to: number) => void;
  onRemove: () => void;
}) {
  const t = useTranslations("processes");
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } = useSortable({ id: stage.key });
  const id = `stage-${stage.key}`;
  const setStatuses = (statuses: DStatus[]) => onChange({ statuses });

  function removeStatus(key: string) {
    const rest = stage.statuses.filter((x) => x.key !== key);
    // A stage always keeps one default status.
    setStatuses(rest.some((x) => x.is_default) ? rest : rest.map((x, i) => ({ ...x, is_default: i === 0 })));
  }

  return (
    <li ref={setNodeRef} style={dragStyle(transform, transition)} className={cn("rounded-lg border bg-surface", isDragging && "relative z-10 shadow-2")}>
      <div className="flex items-center gap-1 p-2 ps-1">
        {!readOnly && (
          <button
            type="button"
            ref={setActivatorNodeRef}
            {...attributes}
            {...listeners}
            aria-label={t("dragStage", { name: stage.name })}
            className="flex size-8 shrink-0 cursor-grab touch-none items-center justify-center rounded-sm text-subtle-foreground hover:bg-surface-subtle focus-visible:ring-3 focus-visible:ring-primary/15 focus-visible:outline-none active:cursor-grabbing pointer-coarse:size-11"
          >
            <GripVerticalIcon className="size-4" aria-hidden />
          </button>
        )}
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={open}
          aria-controls={id}
          aria-label={open ? t("collapse", { name: stage.name }) : t("expand", { name: stage.name })}
          className="flex min-h-11 min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-0.5 rounded-sm px-2 py-1 text-start focus-visible:ring-3 focus-visible:ring-primary/15 focus-visible:outline-none"
        >
          <ChevronDownIcon className={cn("size-4 shrink-0 text-subtle-foreground transition-transform duration-(--duration-fast)", !open && "-rotate-90")} aria-hidden />
          <StageChip name={stage.name || "…"} color={stage.color} />
          <span className="text-xs text-muted-foreground">
            {t(`types.${stage.type}`)} · {t("statusesCount", { count: stage.statuses.length })}
          </span>
        </button>
        {!readOnly && <MoveButtons name={stage.name} index={index} count={count} onMove={onMove} />}
      </div>

      {open && (
        <div id={id} className="grid gap-4 border-t p-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field id={`${id}-name`} label={t("stageName")} maxLength={80} disabled={readOnly} value={stage.name} onChange={(e) => onChange({ name: e.target.value })} />
            <div className="grid gap-1.5">
              <Label htmlFor={`${id}-type`}>{t("type")}</Label>
              <Select id={`${id}-type`} disabled={readOnly} value={stage.type} onChange={(e) => onChange({ type: e.target.value as DStage["type"] })} aria-describedby={`${id}-type-hint`}>
                {TYPES.map((type) => (
                  <option key={type} value={type}>
                    {t(`types.${type}`)}
                  </option>
                ))}
              </Select>
              <p id={`${id}-type-hint`} className="text-xs text-muted-foreground">
                {t("typeHint")}
              </p>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-[1fr_auto]">
            <fieldset className="grid gap-1.5">
              <legend className="mb-1.5 text-sm font-medium">{t("color")}</legend>
              <div className="flex flex-wrap gap-1.5">
                {STAGE_COLORS.map((color) => (
                  <label key={color} className={cn("relative flex size-8 cursor-pointer items-center justify-center rounded-full pointer-coarse:size-11", STAGE_CLASSES[color])}>
                    <input
                      type="radio"
                      name={`${id}-color`}
                      className="peer sr-only"
                      disabled={readOnly}
                      checked={stage.color === color}
                      onChange={() => onChange({ color })}
                    />
                    <span className="sr-only">{t(`colors.${color}`)}</span>
                    <span aria-hidden className="size-3 rounded-full bg-current opacity-0 peer-checked:opacity-100" />
                    <span aria-hidden className="absolute inset-0 rounded-full ring-current peer-checked:ring-2 peer-focus-visible:ring-3 peer-focus-visible:ring-primary/30" />
                  </label>
                ))}
              </div>
            </fieldset>
            <Field
              id={`${id}-sla`}
              type="number"
              inputMode="numeric"
              min={1}
              max={365}
              label={t("sla")}
              hint={t("slaHint")}
              disabled={readOnly}
              className="sm:w-40"
              value={stage.sla_days ?? ""}
              onChange={(e) => onChange({ sla_days: e.target.value ? Math.min(365, Math.max(1, Number(e.target.value))) : null })}
            />
          </div>

          <fieldset className="grid gap-2">
            <legend className="mb-1.5 text-sm font-medium">{t("statuses")}</legend>
            <SortableList items={stage.statuses} nameOf={(x) => x.name} onReorder={setStatuses}>
              <ol className="divide-y rounded-md border">
                {stage.statuses.map((x, i) => (
                  <StatusRow
                    key={x.key}
                    status={x}
                    group={`${id}-default`}
                    index={i}
                    count={stage.statuses.length}
                    readOnly={readOnly}
                    onChange={(change) =>
                      setStatuses(
                        stage.statuses.map((y) =>
                          y.key === x.key ? { ...y, ...change } : change.is_default ? { ...y, is_default: false } : y,
                        ),
                      )
                    }
                    onMove={(to) => setStatuses(move(stage.statuses, i, to))}
                    onRemove={() => removeStatus(x.key)}
                  />
                ))}
              </ol>
            </SortableList>
            {!readOnly && (
              <div className="flex flex-wrap items-center justify-between gap-2">
                {stage.statuses.length < 20 && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() =>
                      setStatuses([...stage.statuses, { key: crypto.randomUUID(), name: t("newStatus"), category: "in_progress", is_default: false }])
                    }
                  >
                    <PlusIcon aria-hidden />
                    {t("addStatus")}
                  </Button>
                )}
                {count > 1 && (
                  <Button variant="ghost" size="sm" className="text-danger" onClick={onRemove}>
                    <Trash2Icon aria-hidden />
                    {t("removeStage")}
                  </Button>
                )}
              </div>
            )}
          </fieldset>
        </div>
      )}
    </li>
  );
}

function StatusRow({
  status,
  group,
  index,
  count,
  readOnly,
  onChange,
  onMove,
  onRemove,
}: {
  status: DStatus;
  group: string;
  index: number;
  count: number;
  readOnly: boolean;
  onChange: (change: Partial<DStatus>) => void;
  onMove: (to: number) => void;
  onRemove: () => void;
}) {
  const t = useTranslations("processes");
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } = useSortable({ id: status.key });
  return (
    <li ref={setNodeRef} style={dragStyle(transform, transition)} className={cn("flex flex-wrap items-center gap-2 bg-surface p-2", isDragging && "relative z-10 shadow-2")}>
      {!readOnly && (
        <button
          type="button"
          ref={setActivatorNodeRef}
            {...attributes}
            {...listeners}
          aria-label={t("dragStatus", { name: status.name })}
          className="flex size-8 shrink-0 cursor-grab touch-none items-center justify-center rounded-sm text-subtle-foreground hover:bg-surface-subtle focus-visible:ring-3 focus-visible:ring-primary/15 focus-visible:outline-none pointer-coarse:size-11"
        >
          <GripVerticalIcon className="size-4" aria-hidden />
        </button>
      )}
      <Input
        aria-label={t("statusName")}
        maxLength={80}
        disabled={readOnly}
        value={status.name}
        onChange={(e) => onChange({ name: e.target.value })}
        className="min-w-0 flex-1 basis-40"
      />
      <div className="flex items-center gap-2">
        <Select
          aria-label={t("category")}
          disabled={readOnly}
          value={status.category}
          onChange={(e) => onChange({ category: e.target.value as DStatus["category"] })}
          className="w-40"
        >
          {CATEGORIES.map((c) => (
            <option key={c} value={c}>
              {t(`categories.${c}`)}
            </option>
          ))}
        </Select>
        <label className="flex min-h-11 cursor-pointer items-center gap-1.5 px-1 text-xs text-muted-foreground">
          <input
            type="radio"
            name={group}
            className="size-4 accent-primary"
            disabled={readOnly}
            checked={status.is_default}
            onChange={() => onChange({ is_default: true })}
            aria-label={t("makeDefault", { name: status.name })}
          />
          {t("default")}
        </label>
        {!readOnly && (
          <>
            <MoveButtons name={status.name} index={index} count={count} onMove={onMove} />
            <Button variant="ghost" size="icon" aria-label={t("removeStatus", { name: status.name })} disabled={count === 1} onClick={onRemove}>
              <Trash2Icon aria-hidden />
            </Button>
          </>
        )}
      </div>
    </li>
  );
}
