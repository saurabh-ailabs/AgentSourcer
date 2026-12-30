"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import {
  ArchiveIcon,
  Building2Icon,
  CircleCheckIcon,
  CircleDashedIcon,
  GlobeIcon,
  LockIcon,
  PlusIcon,
  UsersIcon,
  WorkflowIcon,
} from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { Cell, DataTable, FilterBar, matchesSearch, NoMatch, Row, RowLink } from "@/components/list-view";
import { PageHeader } from "@/components/page-header";
import { Field } from "@/components/form";
import { FormSheet } from "@/components/form-sheet";
import { SharingFields, type Sharing } from "@/components/sharing-fields";
import { StageChip } from "@/components/stage-chip";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { withUndo } from "@/lib/undo";
import { RowMenu } from "@/components/row-menu";
import { useRun } from "@/lib/use-run";

type Process = Schemas["Process"];
type Template = Schemas["Template"];

export const SHARING_ICON = { tenant: GlobeIcon, bu: Building2Icon, team: UsersIcon, private: LockIcon };

type Status = Process["status"];
const FILTERS = ["all", "in_use", "unused", "archived"] as const;

export function ProcessStatusBadge({ status }: { status: Status }) {
  const t = useTranslations("processes.status");
  const icon = { in_use: CircleCheckIcon, unused: CircleDashedIcon, archived: ArchiveIcon }[status];
  return <StatusBadge icon={icon} label={t(status)} tone={status === "in_use" ? "info" : "muted"} />;
}

export function ProcessList({
  processes,
  templates,
  units,
  teams,
  canCreate,
}: {
  processes: Process[];
  templates: Template[];
  units: Schemas["BusinessUnit"][];
  teams: Schemas["Team"][];
  canCreate: boolean;
}) {
  const t = useTranslations("processes");
  const c = useTranslations("common");
  const { run } = useRun();
  const [creating, setCreating] = useState(false);
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("all");
  const [search, setSearch] = useState("");
  // Archive and restore show at once; the server list catches up on the next load.
  const [changed, setChanged] = useState<Record<string, Status>>({});
  const all = processes.map((p) => ({ ...p, status: changed[p.id] ?? p.status }));
  const count = (f: (typeof FILTERS)[number]) => all.filter((p) => f === "all" || p.status === f).length;
  // Archived ones sit last under All.
  const visible = all
    .filter((p) => (filter === "all" || p.status === filter) && matchesSearch(p.name, search))
    .sort((a, b) => Number(a.status === "archived") - Number(b.status === "archived"));
  const mark = (id: string, status?: Status) =>
    setChanged((c) => {
      const next = { ...c };
      if (status) next[id] = status;
      else delete next[id];
      return next;
    });

  async function restore(p: Process) {
    const err = await run(() => api.POST("/processes/{process_id}/restore", { params: { path: { process_id: p.id } } }));
    if (err) return toast.error(err);
    mark(p.id, p.job_count ? "in_use" : "unused");
    toast.success(t("restored", { name: p.name }));
  }

  function archive(p: Process) {
    mark(p.id, "archived");
    const restore = () => mark(p.id);
    withUndo({
      message: t("archived", { name: p.name }),
      undoLabel: c("undo"),
      undo: restore,
      commit: async () => {
        const err = await run(() => api.DELETE("/processes/{process_id}", { params: { path: { process_id: p.id } } }));
        if (err) {
          restore();
          toast.error(err);
        }
      },
    });
  }

  const newButton = canCreate && (
    <Button onClick={() => setCreating(true)}>
      <PlusIcon aria-hidden />
      {t("new")}
    </Button>
  );

  const columns = [
    { label: t("col.process") },
    { label: t("col.status"), className: "w-px whitespace-nowrap" },
    { label: t("col.stages"), className: "hidden lg:table-cell" },
    { label: t("col.jobs"), className: "hidden md:table-cell w-28" },
    { label: c("actionsColumn"), className: "w-px sr-only" },
  ];
  return (
    <>
      <PageHeader title={t("title")} action={processes.length > 0 && newButton} />
      {processes.length > 0 && (
        <FilterBar
          label={t("filter.label")}
          options={FILTERS.map((f) => ({ key: f, label: f === "all" ? t("filter.all") : t(`status.${f}`), count: count(f) }))}
          value={filter}
          onChange={setFilter}
          search={search}
          onSearch={setSearch}
          searchLabel={t("filter.search")}
        />
      )}
      <div className="grid gap-3 p-4 md:p-5 xl:p-6">
        {processes.length === 0 ? (
          <EmptyState icon={WorkflowIcon} title={t("emptyTitle")} body={t("emptyBody")} action={newButton} />
        ) : (
          <>
            {filter !== "all" && <p className="text-sm text-muted-foreground">{t(`filter.hint.${filter}`)}</p>}
            {visible.length === 0 ? (
              <NoMatch>{t("filter.empty")}</NoMatch>
            ) : (
              <DataTable columns={columns}>
                {visible.map((p) => {
                  const Icon = SHARING_ICON[p.visibility];
                  return (
                    <Row key={p.id}>
                      <Cell>
                        <RowLink href={`/processes/${p.id}`}>{p.name}</RowLink>
                        {/* Wraps instead of cutting off: each part stays whole. */}
                        <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-muted-foreground">
                          <span className="inline-flex items-center gap-1">
                            <Icon className="size-3.5 shrink-0" aria-hidden />
                            {t(`visibility.${p.visibility}`)}
                          </span>
                          <span aria-hidden>·</span>
                          <span>{t("stagesCount", { count: p.stages.length })}</span>
                          <span aria-hidden>·</span>
                          <span>{t("version", { version: p.version })}</span>
                          <span className="md:hidden">· {t("jobCount", { count: p.job_count })}</span>
                        </p>
                      </Cell>
                      <Cell>
                        <ProcessStatusBadge status={p.status} />
                      </Cell>
                      <Cell className="hidden lg:table-cell">
                        <ol className="flex flex-wrap gap-1" aria-label={t("stages")}>
                          {p.stages.map((s) => (
                            <li key={s.id}>
                              <StageChip name={s.name} color={s.color} />
                            </li>
                          ))}
                        </ol>
                      </Cell>
                      <Cell className="hidden text-muted-foreground md:table-cell">{t("jobCount", { count: p.job_count })}</Cell>
                      <Cell className="relative z-1 py-0">
                        {p.can_edit && (
                          <RowMenu
                            name={p.name}
                            items={[
                              p.status === "archived"
                                ? { label: t("restore"), onSelect: () => void restore(p) }
                                : { label: t("archive"), onSelect: () => archive(p), destructive: true },
                            ]}
                          />
                        )}
                      </Cell>
                    </Row>
                  );
                })}
              </DataTable>
            )}
          </>
        )}
      </div>
      {creating && <CreateSheet templates={templates} units={units} teams={teams} onClose={() => setCreating(false)} />}
    </>
  );
}

function CreateSheet({
  templates,
  units,
  teams,
  onClose,
}: {
  templates: Template[];
  units: Schemas["BusinessUnit"][];
  teams: Schemas["Team"][];
  onClose: () => void;
}) {
  const t = useTranslations("processes");
  const f = useTranslations("form");
  const router = useRouter();
  const [template, setTemplate] = useState<string | null>(templates[0]?.key ?? null);
  const [name, setName] = useState(templates[0]?.name ?? "");
  const [sharing, setSharing] = useState<Sharing>({ visibility: "tenant", bu_id: null, team_id: null });
  const [error, setError] = useState<string>();

  function pick(key: string | null) {
    // Keep a name the user typed; otherwise follow the template.
    const old = templates.find((x) => x.key === template)?.name ?? "";
    if (!name || name === old) setName(templates.find((x) => x.key === key)?.name ?? "");
    setTemplate(key);
  }

  // Nothing is saved here: the editor creates the process when the user presses Create.
  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError(f("required"));
    const q = new URLSearchParams({ name: name.trim(), visibility: sharing.visibility });
    if (template) q.set("template", template);
    if (sharing.bu_id) q.set("bu_id", sharing.bu_id);
    if (sharing.team_id) q.set("team_id", sharing.team_id);
    router.push(`/processes/new?${q}`);
  }

  const options = [...templates.map((x) => ({ key: x.key, name: x.name, body: x.description, stages: x.stages })), { key: null, name: t("blank"), body: t("blankBody"), stages: [] }];
  return (
    <FormSheet open onOpenChange={(o) => !o && onClose()} title={t("newTitle")} description={t("newBody")} submitLabel={t("continue")} pending={false} onSubmit={submit}>
      <fieldset className="grid gap-2">
        <legend className="mb-1.5 text-sm font-medium">{t("startFrom")}</legend>
        {options.map((o) => (
          <label key={o.key ?? "blank"} className="flex cursor-pointer items-start gap-3 rounded-md border p-3 has-checked:border-primary has-checked:bg-primary/5">
            <input type="radio" name="template" className="mt-0.5 size-4 accent-primary" checked={template === o.key} onChange={() => pick(o.key)} />
            <span className="grid min-w-0 gap-1.5">
              <span className="text-sm font-medium">{o.name}</span>
              <span className="text-xs text-muted-foreground">{o.body}</span>
              {o.stages.length > 0 && (
                <span className="flex flex-wrap gap-1">
                  {o.stages.map((s) => (
                    <StageChip key={s.name} name={s.name} color={s.color} />
                  ))}
                </span>
              )}
            </span>
          </label>
        ))}
      </fieldset>
      <Field id="process-name" label={t("name")} placeholder={t("namePlaceholder")} maxLength={120} autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} error={error} />
      <SharingFields value={sharing} onChange={setSharing} units={units} teams={teams} />
    </FormSheet>
  );
}
