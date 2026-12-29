"use client";

import { useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { KanbanIcon, LockIcon, UserPlusIcon, UsersIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { EmptyState } from "@/components/empty-state";
import { Cell, DataTable, Row, RowLink } from "@/components/list-view";
import { placeLabel } from "@/components/location-fields";
import { StageChip } from "@/components/stage-chip";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import { ImportPanel } from "../candidates/import-panel";
import { AddCandidateSheet } from "./add-candidate-sheet";
import { ResumeUploads } from "./resume-uploads";

type Job = Schemas["Job"];
type Entry = Schemas["JobCandidate"];
type Stage = Job["process"]["stages"][number];

// A job's candidates: a table (Candidates tab) or one column per stage (Pipeline tab). Every
// move is a select, so it works by tap and keyboard; drag-and-drop on the board comes later.
export function JobCandidates({
  job,
  entries,
  setEntries,
  canMove,
  view,
}: {
  job: Job;
  entries: Entry[] | null; // null: the member can't see candidates
  setEntries: (fn: (e: Entry[]) => Entry[]) => void;
  canMove: boolean;
  view: "table" | "board";
}) {
  const t = useTranslations("candidates");
  const c = useTranslations("common");
  const locale = useLocale();
  const [adding, setAdding] = useState(false);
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

  const controls = (e: Entry) => <MoveControls entry={e} stages={stages} disabled={!canMove} onMove={(st, su) => void move(e, st, su)} />;
  const where = (e: Entry) =>
    [e.candidate.current_title, e.candidate.current_company, e.candidate.location && placeLabel(e.candidate.location, locale)].filter(Boolean).join(" · ");

  return (
    <section className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">{t("count", { count: entries.length })}</p>
        {addButton}
      </div>
      {uploads}
      {view === "table" ? (
        <DataTable
          columns={[
            { label: t("col.candidate") },
            { label: t("col.stage"), className: "w-48" },
            { label: t("col.status"), className: "hidden md:table-cell w-48" },
            { label: t("col.source"), className: "hidden lg:table-cell" },
            { label: t("col.added"), className: "hidden xl:table-cell w-32" },
          ]}
        >
          {entries.map((e) => (
              <Row key={e.id}>
                <Cell>
                  <RowLink href={`/candidates/${e.candidate_id}`}>{e.candidate.full_name}</RowLink>
                  <p className="text-xs break-words text-muted-foreground">{where(e)}</p>
                </Cell>
                <Cell className="relative z-1">
                  <StagePick entry={e} stages={stages} disabled={!canMove} onMove={(st) => void move(e, st, null)} />
                  <div className="mt-1.5 md:hidden">
                    <StatusPick entry={e} stage={stage(e.stage_id)} disabled={!canMove} onMove={(su) => void move(e, e.stage_id, su)} />
                  </div>
                </Cell>
                <Cell className="relative z-1 hidden md:table-cell">
                  <StatusPick entry={e} stage={stage(e.stage_id)} disabled={!canMove} onMove={(su) => void move(e, e.stage_id, su)} />
                </Cell>
                <Cell className="hidden text-muted-foreground lg:table-cell">{t(`source.${e.source}`)}</Cell>
                <Cell className="hidden text-muted-foreground xl:table-cell">{day.format(new Date(e.added_at))}</Cell>
              </Row>
          ))}
        </DataTable>
      ) : (
        // Columns scroll sideways on narrow screens; each card keeps its own move controls.
        <div className="-mx-4 flex snap-x gap-3 overflow-x-auto px-4 pb-2 md:mx-0 md:px-0">
          {stages.map((s) => {
            const here = entries.filter((e) => e.stage_id === s.id);
            return (
              <section key={s.id} aria-label={s.name} className="flex w-72 shrink-0 snap-start flex-col gap-2 rounded-lg bg-surface-subtle p-2">
                <h3 className="flex items-center justify-between gap-2 px-1 py-1 text-sm font-medium">
                  <StageChip name={s.name} color={s.color} />
                  <span className="text-xs tabular-nums text-muted-foreground">{here.length}</span>
                </h3>
                <ul className="grid gap-2">
                  {here.map((e) => (
                    <li key={e.id} className="relative grid gap-2 rounded-md border bg-surface p-3">
                      <div className="min-w-0">
                        <RowLink href={`/candidates/${e.candidate_id}`}>{e.candidate.full_name}</RowLink>
                        <p className="text-xs break-words text-muted-foreground">{where(e)}</p>
                      </div>
                      <div className="relative z-1">{controls(e)}</div>
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
        </div>
      )}
      {sheet}
    </section>
  );
}

function StagePick({ entry, stages, disabled, onMove }: { entry: Entry; stages: Stage[]; disabled: boolean; onMove: (stageId: string) => void }) {
  const t = useTranslations("candidates");
  return (
    <Select aria-label={t("stageOf", { name: entry.candidate.full_name })} value={entry.stage_id} disabled={disabled} onChange={(ev) => onMove(ev.target.value)}>
      {stages.map((s) => (
        <option key={s.id} value={s.id}>
          {s.name}
        </option>
      ))}
    </Select>
  );
}

function StatusPick({ entry, stage, disabled, onMove }: { entry: Entry; stage?: Stage; disabled: boolean; onMove: (statusId: string) => void }) {
  const t = useTranslations("candidates");
  return (
    <Select aria-label={t("statusOf", { name: entry.candidate.full_name })} value={entry.status_id} disabled={disabled} onChange={(ev) => onMove(ev.target.value)}>
      {(stage?.statuses ?? []).map((s) => (
        <option key={s.id} value={s.id}>
          {s.name}
        </option>
      ))}
    </Select>
  );
}

function MoveControls({ entry, stages, disabled, onMove }: { entry: Entry; stages: Stage[]; disabled: boolean; onMove: (stageId: string, statusId: string | null) => void }) {
  return (
    <div className="grid gap-1.5">
      <StagePick entry={entry} stages={stages} disabled={disabled} onMove={(st) => onMove(st, null)} />
      <StatusPick entry={entry} stage={stages.find((s) => s.id === entry.stage_id)} disabled={disabled} onMove={(su) => onMove(entry.stage_id, su)} />
    </div>
  );
}
