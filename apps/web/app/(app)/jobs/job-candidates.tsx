"use client";

import { useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { ArrowRightLeftIcon, KanbanIcon, ListIcon, LockIcon, UserPlusIcon, UsersIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { FormSheet } from "@/components/form-sheet";
import { Cell, DataTable, Row, RowLink } from "@/components/list-view";
import { placeLabel } from "@/components/location-fields";
import { StageChip } from "@/components/stage-chip";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import { ImportPanel } from "../candidates/import-panel";
import { AddCandidateSheet } from "./add-candidate-sheet";
import { ResumeUploads } from "./resume-uploads";

type Job = Schemas["Job"];
type Entry = Schemas["JobCandidate"];
type Stage = Job["process"]["stages"][number];

// A job's candidates as a table or a board (one column per stage), switched in place. Moving
// someone is one Move button (a sheet with stage and status), so it works by tap and keyboard;
// drag-and-drop on the board comes later.
export function JobCandidates({
  job,
  entries,
  setEntries,
  canMove,
  view,
  setView,
}: {
  job: Job;
  entries: Entry[] | null; // null: the member can't see candidates
  setEntries: (fn: (e: Entry[]) => Entry[]) => void;
  canMove: boolean;
  view: "table" | "board";
  setView: (v: "table" | "board") => void;
}) {
  const t = useTranslations("candidates");
  const c = useTranslations("common");
  const locale = useLocale();
  const [adding, setAdding] = useState(false);
  const [moving, setMoving] = useState<Entry | null>(null);
  const stages = job.process.stages;
  const stage = (id: string) => stages.find((s) => s.id === id);
  const open = !job.status.startsWith("closed");
  const day = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" });

  async function move(e: Entry, stageId: string, statusId: string | null, undo = true) {
    const { data, response } = await api.PATCH("/pipeline-entries/{entry_id}", {
      params: { path: { entry_id: e.id } },
      body: { stage_id: stageId, status_id: statusId },
    });
    if (!data) return toast.error(t(response.status === 409 ? "errors.invalid_stage" : "errors.generic"));
    setEntries((all) => all.map((x) => (x.id === e.id ? data : x)));
    if (undo)
      toast.success(t("moved", { name: e.candidate.full_name, stage: stage(data.stage_id)?.name ?? "" }), {
        duration: 10_000,
        action: { label: c("undo"), onClick: () => void move(data, e.stage_id, e.status_id, false) },
      });
  }

  if (entries === null) return <EmptyState icon={LockIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;
  const addButton = canMove && open && (
    <Button onClick={() => setAdding(true)}>
      <UserPlusIcon aria-hidden />
      {t("add")}
    </Button>
  );
  const sheet = adding && <AddCandidateSheet jobId={job.id} onClose={() => setAdding(false)} onAdded={(e) => setEntries((all) => [e, ...all])} />;
  // A resume became a candidate: take the new list from the server (it may have added several).
  const reload = async () => {
    const { data } = await api.GET("/jobs/{job_id}/candidates", { params: { path: { job_id: job.id } } });
    if (data) setEntries(() => data);
  };
  const uploads = canMove && open && (
    <>
      <ResumeUploads jobId={job.id} onAdded={() => void reload()} />
      <ImportPanel target={{ kind: "job", jobId: job.id }} onAdded={() => void reload()} />
    </>
  );
  if (entries.length === 0)
    return (
      <div className="grid gap-4">
        {uploads}
        <EmptyState icon={view === "board" ? KanbanIcon : UsersIcon} title={t("emptyTitle")} body={open ? t("emptyBody") : t("closedBody")} action={addButton} />
        {sheet}
      </div>
    );

  const where = (e: Entry) =>
    [e.candidate.current_title, e.candidate.current_company, e.candidate.location && placeLabel(e.candidate.location, locale)].filter(Boolean).join(" · ");
  const statusName = (e: Entry) => stage(e.stage_id)?.statuses.find((x) => x.id === e.status_id)?.name ?? "";
  const moveButton = (e: Entry) =>
    canMove && (
      <Button size="sm" variant="secondary" aria-label={t("moveOf", { name: e.candidate.full_name })} onClick={() => setMoving(e)}>
        <ArrowRightLeftIcon aria-hidden />
        <span className="hidden sm:inline">{t("move")}</span>
      </Button>
    );

  return (
    <section className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <p className="text-sm text-muted-foreground">{t("count", { count: entries.length })}</p>
          <ViewSwitch view={view} onChange={setView} />
        </div>
        {addButton}
      </div>
      {uploads}
      {view === "table" ? (
        <DataTable
          columns={[
            { label: t("col.candidate") },
            { label: t("col.stage"), className: "hidden sm:table-cell w-56" },
            { label: t("col.source"), className: "hidden lg:table-cell w-36" },
            { label: t("col.added"), className: "hidden xl:table-cell w-32" },
            { label: "", className: "w-12 sm:w-28" },
          ]}
        >
          {entries.map((e) => {
            const st = stage(e.stage_id);
            return (
              <Row key={e.id}>
                <Cell className="py-3">
                  <RowLink href={`/candidates/${e.candidate_id}`}>{e.candidate.full_name}</RowLink>
                  {where(e) && <p className="mt-0.5 text-sm break-words text-muted-foreground">{where(e)}</p>}
                  {/* Phone: the stage sits under the name so the name gets the full width. */}
                  <div className="mt-1.5 flex flex-wrap items-center gap-x-2 sm:hidden">
                    {st && <StageChip name={st.name} color={st.color} />}
                    <span className="text-sm text-muted-foreground">{statusName(e)}</span>
                  </div>
                </Cell>
                <Cell className="hidden sm:table-cell">
                  {st && <StageChip name={st.name} color={st.color} />}
                  <p className="mt-1 text-sm text-muted-foreground">{statusName(e)}</p>
                </Cell>
                <Cell className="hidden text-muted-foreground lg:table-cell">{t(`source.${e.source}`)}</Cell>
                <Cell className="hidden text-muted-foreground xl:table-cell">{day.format(new Date(e.added_at))}</Cell>
                <Cell className="relative z-1 text-end">{moveButton(e)}</Cell>
              </Row>
            );
          })}
        </DataTable>
      ) : (
        // Columns scroll sideways on narrow screens; Move on each card is the tap way to change stage.
        <div className="-mx-4 flex snap-x gap-3 overflow-x-auto px-4 pb-2 md:mx-0 md:px-0">
          {stages.map((s) => {
            const here = entries.filter((e) => e.stage_id === s.id);
            return (
              <section key={s.id} aria-label={s.name} className="flex w-72 shrink-0 snap-start flex-col gap-2 rounded-lg bg-surface-subtle p-2">
                <h3 className="flex items-center justify-between gap-2 px-1 py-1 text-sm font-medium">
                  <StageChip name={s.name} color={s.color} />
                  <span className="text-sm tabular-nums text-muted-foreground">{here.length}</span>
                </h3>
                <ul className="grid gap-2">
                  {here.map((e) => (
                    <li key={e.id} className="relative grid gap-2 rounded-md border bg-surface p-3">
                      <div className="min-w-0">
                        <RowLink href={`/candidates/${e.candidate_id}`}>{e.candidate.full_name}</RowLink>
                        {where(e) && <p className="mt-0.5 text-sm break-words text-muted-foreground">{where(e)}</p>}
                      </div>
                      <div className="relative z-1 flex items-center justify-between gap-2">
                        <span className="text-sm text-muted-foreground">{statusName(e)}</span>
                        {moveButton(e)}
                      </div>
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
        </div>
      )}
      {moving && (
        <MoveSheet
          entry={moving}
          stages={stages}
          onClose={() => setMoving(null)}
          onMove={(st, su) => {
            setMoving(null);
            void move(moving, st, su);
          }}
        />
      )}
      {sheet}
    </section>
  );
}

function ViewSwitch({ view, onChange }: { view: "table" | "board"; onChange: (v: "table" | "board") => void }) {
  const t = useTranslations("candidates");
  return (
    <div role="group" aria-label={t("viewLabel")} className="inline-flex rounded-md border bg-surface p-0.5">
      {(["table", "board"] as const).map((v) => {
        const Icon = v === "table" ? ListIcon : KanbanIcon;
        return (
          <button
            key={v}
            type="button"
            aria-pressed={view === v}
            onClick={() => onChange(v)}
            className="inline-flex h-8 items-center gap-1.5 rounded-sm px-2.5 text-sm text-muted-foreground transition-colors duration-(--duration-fast) hover:text-foreground aria-pressed:bg-surface-subtle aria-pressed:font-medium aria-pressed:text-foreground pointer-coarse:h-11"
          >
            <Icon className="size-4" aria-hidden />
            {t(`view.${v}`)}
          </button>
        );
      })}
    </div>
  );
}

// The one way to move someone (by tap or keyboard): pick a stage, then its status.
function MoveSheet({ entry, stages, onClose, onMove }: { entry: Entry; stages: Stage[]; onClose: () => void; onMove: (stageId: string, statusId: string | null) => void }) {
  const t = useTranslations("candidates");
  const [stageId, setStageId] = useState(entry.stage_id);
  const statuses = stages.find((s) => s.id === stageId)?.statuses ?? [];
  const [statusId, setStatusId] = useState(entry.status_id);
  const status = statuses.some((x) => x.id === statusId) ? statusId : (statuses.find((x) => x.is_default)?.id ?? statuses[0]?.id ?? "");
  return (
    <FormSheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={t("moveTitle", { name: entry.candidate.full_name })}
      submitLabel={t("move")}
      pending={false}
      disabled={stageId === entry.stage_id && status === entry.status_id}
      onSubmit={(e) => {
        e.preventDefault();
        onMove(stageId, status || null);
      }}
    >
      <div className="grid gap-1.5">
        <Label htmlFor="move-stage">{t("col.stage")}</Label>
        <Select id="move-stage" value={stageId} onChange={(ev) => setStageId(ev.target.value)}>
          {stages.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </Select>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="move-status">{t("col.status")}</Label>
        <Select id="move-status" value={status} onChange={(ev) => setStatusId(ev.target.value)}>
          {statuses.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </Select>
      </div>
    </FormSheet>
  );
}
