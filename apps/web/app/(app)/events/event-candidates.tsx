"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import {
  ArrowRightLeftIcon,
  LockIcon,
  SlidersHorizontalIcon,
  UsersIcon,
} from "lucide-react";
import type { Schemas } from "api-client";
import { ClashBadge } from "@/components/clash";
import { EmptyState } from "@/components/empty-state";
import { FormSheet } from "@/components/form-sheet";
import { Cell, DataTable, Row, RowLink } from "@/components/list-view";
import { placeLabel } from "@/components/location-fields";
import { MatchScore } from "@/components/match-score";
import { StageChip } from "@/components/stage-chip";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import { MoveSheet } from "../jobs/job-candidates";

type Job = Schemas["Job"];
type Entry = Schemas["JobCandidate"];
type StageType = Job["process"]["stages"][number]["type"];
type Line = { entry: Entry; job: Job };

const TYPES: StageType[] = [
  "sourced",
  "screening",
  "assessment",
  "interview",
  "offer",
  "hired",
  "rejected",
  "custom",
];

// Everyone in the event's jobs in one list, with a job column (PRD §6.2). Jobs can use
// different processes, so the stage filter uses the stage type every process shares.
// shortcut: one request per job (each job's own list and access rules); add an event endpoint
// when events hold many jobs. Bulk move and export come later.
export function EventCandidates({
  jobs,
  canMove,
}: {
  jobs: Job[];
  canMove: boolean;
}) {
  const t = useTranslations("events.candidates");
  const ct = useTranslations("candidates");
  const types = useTranslations("processes.types");
  const c = useTranslations("common");
  const locale = useLocale();
  const [lines, setLines] = useState<Line[] | null | "denied">(null);
  const [query, setQuery] = useState("");
  const [jobId, setJobId] = useState("");
  const [type, setType] = useState<StageType | "">("");
  const [minScore, setMinScore] = useState(0);
  const [moving, setMoving] = useState<Line | null>(null);
  const [filtering, setFiltering] = useState<{ jobId: string; type: StageType | ""; minScore: number } | null>(null); // the filters when the sheet opened, for Cancel
  const ids = jobs.map((j) => j.id).join();

  useEffect(() => {
    let live = true;
    void Promise.all(
      jobs.map((job) =>
        api
          .GET("/jobs/{job_id}/candidates", {
            params: { path: { job_id: job.id } },
          })
          .then((r) => ({ job, r })),
      ),
    ).then((all) => {
      if (!live) return;
      if (all.some(({ r }) => r.response.status === 403))
        return setLines("denied");
      setLines(
        all
          .flatMap(({ job, r }) =>
            (r.data ?? []).map((entry) => ({ entry, job })),
          )
          .sort((a, b) => b.entry.added_at.localeCompare(a.entry.added_at)),
      );
    });
    return () => {
      live = false;
    };
  }, [ids]); // eslint-disable-line react-hooks/exhaustive-deps -- reload only when the event's jobs change

  async function move(
    line: Line,
    stageId: string,
    statusId: string | null,
    undo = true,
  ) {
    const { entry, job } = line;
    const { data, response } = await api.PATCH("/pipeline-entries/{entry_id}", {
      params: { path: { entry_id: entry.id } },
      body: { stage_id: stageId, status_id: statusId },
    });
    if (!data)
      return toast.error(
        ct(response.status === 409 ? "errors.invalid_stage" : "errors.generic"),
      );
    setLines((all) =>
      Array.isArray(all)
        ? all.map((l) => (l.entry.id === entry.id ? { job, entry: data } : l))
        : all,
    );
    if (undo)
      toast.success(
        ct("moved", {
          name: entry.candidate.full_name,
          stage:
            job.process.stages.find((s) => s.id === data.stage_id)?.name ?? "",
        }),
        {
          duration: 10_000,
          action: {
            label: c("undo"),
            onClick: () =>
              void move(
                { job, entry: data },
                entry.stage_id,
                entry.status_id,
                false,
              ),
          },
        },
      );
  }

  if (lines === "denied")
    return (
      <EmptyState
        icon={LockIcon}
        title={ct("noAccessTitle")}
        body={ct("noAccessBody")}
      />
    );
  if (lines === null)
    return (
      <div role="status" aria-label={t("loading")} className="grid gap-2">
        <div className="h-10 skeleton" />
        {Array.from({ length: 8 }, (_, i) => (
          <div key={i} className="h-16 skeleton" />
        ))}
      </div>
    );
  if (lines.length === 0)
    return (
      <EmptyState
        icon={UsersIcon}
        title={t("emptyTitle")}
        body={jobs.length ? t("emptyBody") : t("noJobsBody")}
      />
    );

  const stageOf = (l: Line) =>
    l.job.process.stages.find((s) => s.id === l.entry.stage_id);
  const statusOf = (l: Line) =>
    stageOf(l)?.statuses.find((x) => x.id === l.entry.status_id)?.name ?? "";
  const where = (e: Entry) =>
    [
      e.candidate.current_title,
      e.candidate.current_company,
      e.candidate.location && placeLabel(e.candidate.location, locale),
    ]
      .filter(Boolean)
      .join(" · ");
  const q = query.trim().toLowerCase();
  const shown = lines.filter(
    (l) =>
      (!q || l.entry.candidate.full_name.toLowerCase().includes(q)) &&
      (!jobId || l.job.id === jobId) &&
      (!type || stageOf(l)?.type === type) &&
      (l.entry.match?.score ?? 0) >= minScore,
  );
  const active = [jobId, type, minScore].filter(Boolean).length;
  const filters = (at: "wide" | "sheet") => (
    <>
      <div className="grid gap-1.5">
        <Label htmlFor={`ev-cand-job-${at}`}>{t("job")}</Label>
        <Select
          id={`ev-cand-job-${at}`}
          value={jobId}
          onChange={(e) => setJobId(e.target.value)}
        >
          <option value="">{t("allJobs")}</option>
          {[...jobs]
            .sort((a, b) => a.title.localeCompare(b.title))
            .map((j) => (
              <option key={j.id} value={j.id}>
                {j.title}
              </option>
            ))}
        </Select>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor={`ev-cand-stage-${at}`}>{t("stage")}</Label>
        <Select
          id={`ev-cand-stage-${at}`}
          value={type}
          onChange={(e) => setType(e.target.value as StageType | "")}
        >
          <option value="">{t("allStages")}</option>
          {TYPES.map((s) => (
            <option key={s} value={s}>
              {types(s)}
            </option>
          ))}
        </Select>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor={`ev-cand-min-${at}`}>{ct("match.min")}</Label>
        <Select
          id={`ev-cand-min-${at}`}
          value={minScore}
          onChange={(e) => setMinScore(Number(e.target.value))}
        >
          {[0, 50, 70, 85].map((n) => (
            <option key={n} value={n}>
              {n ? ct("match.atLeast", { score: n }) : ct("match.any")}
            </option>
          ))}
        </Select>
      </div>
    </>
  );
  const people = new Set(lines.map((l) => l.entry.candidate_id)).size;
  const moveButton = (l: Line) =>
    canMove &&
    !l.job.status.startsWith("closed") && (
      <Button
        size="sm"
        variant="secondary"
        aria-label={ct("moveOf", { name: l.entry.candidate.full_name })}
        onClick={() => setMoving(l)}
      >
        <ArrowRightLeftIcon aria-hidden />
        <span className="hidden sm:inline">{ct("move")}</span>
      </Button>
    );

  return (
    <section className="grid gap-3">
      <p className="text-sm text-muted-foreground">
        {shown.length !== lines.length
          ? t("countOf", { count: shown.length, total: lines.length })
          : people === lines.length
            ? ct("count", { count: people })
            : t("count", { count: lines.length, people })}
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <div className="grid min-w-0 flex-1 gap-1.5 sm:w-64 sm:flex-none">
          <Label htmlFor="ev-cand-q">{t("search")}</Label>
          <Input
            id="ev-cand-q"
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        {/* Phone: the other filters open in a bottom sheet. */}
        <Button
          variant="secondary"
          className="sm:hidden"
          aria-haspopup="dialog"
          onClick={() => setFiltering({ jobId, type, minScore })}
        >
          <SlidersHorizontalIcon aria-hidden />
          {active ? t("filtersOn", { count: active }) : t("filters")}
        </Button>
        <div className="hidden flex-wrap items-end gap-3 sm:flex">
          {filters("wide")}
        </div>
      </div>
      {filtering && (
        <FormSheet
          open
          onOpenChange={(o) => {
            if (o) return;
            setJobId(filtering.jobId);
            setType(filtering.type);
            setMinScore(filtering.minScore);
            setFiltering(null);
          }}
          title={t("filters")}
          submitLabel={t("showResults", { count: shown.length })}
          pending={false}
          onSubmit={(e) => {
            e.preventDefault();
            setFiltering(null);
          }}
        >
          <div className="grid gap-4">{filters("sheet")}</div>
        </FormSheet>
      )}
      {shown.length === 0 ? (
        <p className="py-6 text-sm text-muted-foreground">{t("noMatch")}</p>
      ) : (
        <DataTable
          columns={[
            { label: ct("col.candidate") },
            { label: t("job"), className: "hidden md:table-cell w-56" },
            { label: ct("col.stage"), className: "hidden sm:table-cell w-52" },
            { label: ct("col.match"), className: "hidden lg:table-cell w-36" },
            { label: "", className: "w-12 sm:w-28" },
          ]}
        >
          {shown.map((l) => {
            const st = stageOf(l);
            return (
              <Row key={l.entry.id}>
                <Cell className="py-3">
                  <RowLink href={`/candidates/${l.entry.candidate_id}`}>
                    {l.entry.candidate.full_name}
                  </RowLink>
                  {where(l.entry) && (
                    <p className="mt-0.5 text-sm break-words text-muted-foreground">
                      {where(l.entry)}
                    </p>
                  )}
                  {l.entry.clashes.length > 0 && (
                    <span className="mt-1 flex">
                      <ClashBadge clashes={l.entry.clashes} />
                    </span>
                  )}
                  {/* Narrow screens: job, stage and match sit under the name. */}
                  <p className="mt-1 text-sm break-words md:hidden">
                    {l.job.title}
                  </p>
                  <div className="mt-1.5 flex flex-wrap items-center gap-x-2 lg:hidden">
                    <span className="contents sm:hidden">
                      {st && <StageChip name={st.name} color={st.color} />}
                      <span className="text-sm text-muted-foreground">
                        {statusOf(l)}
                      </span>
                    </span>
                    <MatchScore match={l.entry.match} />
                  </div>
                </Cell>
                <Cell className="hidden break-words md:table-cell">
                  {l.job.title}
                </Cell>
                <Cell className="hidden sm:table-cell">
                  {st && <StageChip name={st.name} color={st.color} />}
                  <p className="mt-1 text-sm text-muted-foreground">
                    {statusOf(l)}
                  </p>
                </Cell>
                <Cell className="hidden lg:table-cell">
                  <MatchScore match={l.entry.match} />
                </Cell>
                <Cell className="relative z-1 text-end">{moveButton(l)}</Cell>
              </Row>
            );
          })}
        </DataTable>
      )}
      {moving && (
        <MoveSheet
          entry={moving.entry}
          stages={moving.job.process.stages}
          onClose={() => setMoving(null)}
          onMove={(st, su) => {
            setMoving(null);
            void move(moving, st, su);
          }}
        />
      )}
    </section>
  );
}
