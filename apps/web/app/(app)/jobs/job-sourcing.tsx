"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { toast } from "sonner";
import { AlertTriangleIcon, BookmarkIcon, CheckCheckIcon, CheckIcon, CircleDashedIcon, LoaderIcon, SlidersHorizontalIcon, SparklesIcon, XIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { cn } from "cn";
import { EmptyState } from "@/components/empty-state";
import { FormSheet } from "@/components/form-sheet";
import { placeLabel } from "@/components/location-fields";
import { ClashNote } from "@/components/clash";
import { CoverageChips } from "@/components/match-score";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";

type View = Schemas["SourcingView"];
type Run = Schemas["Run"];
type Match = Schemas["Match"];
type Reason = NonNullable<Match["decision_reason"]>;
const COUNTS = [10, 25, 50, 100];
const REASONS: Reason[] = ["too_junior", "too_senior", "missing_skill", "wrong_location", "wrong_background", "other"];
const DONE = new Set(["completed", "cancelled", "failed"]);

function errorCode(error: unknown): string {
  const d = (error as { detail?: unknown } | undefined)?.detail;
  return typeof d === "string" ? d : "generic";
}

// The job's Sourcing tab (PRD §7): what a run searches for, its cost, live progress, and the
// ranked matches to accept into the pipeline or reject with a reason.
export function JobSourcing({ jobId, runOpen, setRunOpen, onAccepted }: { jobId: string; runOpen: boolean; setRunOpen: (open: boolean) => void; onAccepted: () => void }) {
  const t = useTranslations("sourcing");
  const [view, setView] = useState<View | null>(null);
  const [failed, setFailed] = useState(false);
  const [run, setRun] = useState<Run | null>(null);
  const [matches, setMatches] = useState<Match[] | null>(null);
  const [learned, setLearned] = useState(false);
  const stream = useRef<EventSource | null>(null);

  const loadResults = useCallback(async (id: string) => {
    const { data } = await api.GET("/sourcing/runs/{run_id}", { params: { path: { run_id: id } } });
    if (data) {
      setRun(data.run);
      setMatches(data.matches);
      setLearned(data.learned);
    }
  }, []);

  const follow = useCallback(
    (r: Run) => {
      stream.current?.close();
      setRun(r);
      setMatches(null);
      const es = new EventSource(`/api/sourcing/runs/${r.id}/events`);
      es.onmessage = (ev) => {
        const p = JSON.parse(ev.data) as Pick<Run, "status" | "current_step" | "stage_counts">;
        setRun((x) => x && { ...x, ...p });
        if (DONE.has(p.status)) {
          es.close();
          void loadResults(r.id);
        }
      };
      es.onerror = () => {
        es.close();
        void loadResults(r.id);
      };
      stream.current = es;
    },
    [loadResults],
  );

  useEffect(() => {
    void api.GET("/jobs/{job_id}/sourcing", { params: { path: { job_id: jobId } } }).then(({ data }) => {
      if (!data) return setFailed(true);
      setView(data);
      const last = data.runs[0];
      if (last && DONE.has(last.status)) void loadResults(last.id);
      else if (last) follow(last);
    });
    return () => stream.current?.close();
  }, [jobId, follow, loadResults]);

  if (failed) return <EmptyState icon={SparklesIcon} title={t("noAccessTitle")} body={t("noAccessBody")} />;
  if (!view)
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
        <LoaderIcon className="size-4 animate-spin motion-reduce:animate-none" aria-hidden />
        {t("loading")}
      </p>
    );

  const running = run !== null && !DONE.has(run.status);
  return (
    <div className="grid gap-4">
      <BriefCard view={view} running={running} />
      {run && running && <RunProgress run={run} />}
      {run?.status === "failed" && (
        <p role="alert" className="flex items-center gap-2 rounded-lg border border-danger bg-danger-soft p-3 text-sm">
          <AlertTriangleIcon className="size-4 shrink-0 text-danger" aria-hidden />
          {t("failed")}
        </p>
      )}
      {run?.status === "completed" && matches && (
        <Results
          run={run}
          matches={matches}
          learned={learned}
          reload={() => loadResults(run.id)}
          onAccepted={onAccepted}
          onFindMore={
            view.can_run
              ? (r) => {
                  setView({ ...view, runs: [r, ...view.runs] });
                  follow(r);
                }
              : undefined
          }
        />
      )}
      {!run && <EmptyState icon={SparklesIcon} title={t("emptyTitle")} body={view.can_run ? t("emptyBody") : t("emptyNoRun")} />}
      <RunSheet
        open={runOpen}
        view={view}
        onOpenChange={setRunOpen}
        onStarted={(r) => {
          setRunOpen(false);
          setView({ ...view, runs: [r, ...view.runs] });
          follow(r);
        }}
        jobId={jobId}
      />
    </div>
  );
}

// The page header's "Source candidates" starts a run; this card only says what it searches for.
function BriefCard({ view, running }: { view: View; running: boolean }) {
  const t = useTranslations("sourcing");
  const b = view.brief;
  const experience = b.experience_min !== null || b.experience_max !== null ? t("years", { min: b.experience_min ?? 0, max: b.experience_max ?? "+" }) : null;
  return (
    <section className="grid gap-3 rounded-lg border bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="grid min-w-0 gap-1">
          <h2 className="text-sm font-medium">{t("searchesFor")}</h2>
          <p className="text-sm break-words text-muted-foreground">{[b.title, experience, b.locations.map((l) => l.label).join(", "), b.work_mode && t(`workMode.${b.work_mode}`)].filter(Boolean).join(" · ")}</p>
        </div>
        {running && (
          <span className="inline-flex items-center gap-1.5 text-sm text-ai">
            <LoaderIcon className="size-4 animate-spin motion-reduce:animate-none" aria-hidden />
            {t("running")}
          </span>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-sm text-muted-foreground">{t("mustHave")}</span>
        {b.must_have.length ? (
          b.must_have.map((k) => (
            <span key={k.label} className="rounded-md border bg-surface-subtle px-2 py-0.5 text-sm">
              {k.label}
            </span>
          ))
        ) : (
          <span className="text-sm text-subtle-foreground">{t("noSkills")}</span>
        )}
      </div>
      <Fairness flags={b.fairness_flags} />
      <p className="text-xs text-muted-foreground">{view.estimate.ai ? t("aiOn") : t("aiOff")}</p>
    </section>
  );
}

export function Fairness({ flags }: { flags: View["brief"]["fairness_flags"] }) {
  const t = useTranslations("sourcing");
  if (!flags.length) return null;
  return (
    <div role="note" className="flex gap-2 rounded-md border border-warning bg-warning-soft p-3 text-sm">
      <AlertTriangleIcon className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
      <div className="grid gap-1">
        <p className="font-medium">{t("fairnessTitle")}</p>
        <p>{t("fairnessBody", { words: flags.map((f) => `“${f.text}”`).join(", ") })}</p>
      </div>
    </div>
  );
}

type SourceKey = NonNullable<Schemas["RunIn"]["sources"]>[number]; // boards can't be ticked

function RunSheet({ open, onOpenChange, view, jobId, onStarted }: { open: boolean; onOpenChange: (o: boolean) => void; view: View; jobId: string; onStarted: (r: Run) => void }) {
  const t = useTranslations("sourcing");
  const locale = useLocale();
  const [count, setCount] = useState(50);
  const [depth, setDepth] = useState<Run["depth"]>("bank");
  // Suggested for the job's country and role (PRD §9.3); only sources that can run now.
  const [picked, setPicked] = useState(() => view.sources.filter((c) => c.recommended && !c.needs).map((c) => c.key));
  const [pending, setPending] = useState(false);
  // The estimate is for 50; cost grows with the count (the AI reads up to twice as many).
  // Only the platform admin gets a cost from the API; nobody else sees one.
  const cost = view.estimate.cost_usd === null ? null : (view.estimate.cost_usd * count) / view.estimate.requested_count;
  const money = cost === null ? "" : new Intl.NumberFormat(locale, { style: "currency", currency: "USD", maximumFractionDigits: 2, minimumFractionDigits: 2 }).format(Math.max(cost, 0.01));
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setPending(true);
    const { data, error } = await api.POST("/jobs/{job_id}/sourcing/runs", { params: { path: { job_id: jobId } }, body: { requested_count: count, depth, sources: depth === "standard" ? (picked as SourceKey[]) : null } });
    setPending(false);
    if (!data) return toast.error(t(`errors.${errorCode(error)}`));
    onStarted(data);
  }
  return (
    <FormSheet open={open} onOpenChange={onOpenChange} title={t("sheetTitle")} description={t("sheetBody")} submitLabel={t("start")} pending={pending} onSubmit={(e) => void submit(e)}>
      <div className="grid gap-1.5">
        <Label htmlFor="sourcing-count">{t("count")}</Label>
        <Select id="sourcing-count" value={count} onChange={(e) => setCount(Number(e.target.value))}>
          {COUNTS.map((n) => (
            <option key={n} value={n}>
              {t("countOption", { count: n })}
            </option>
          ))}
        </Select>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="sourcing-depth">{t("depth")}</Label>
        <Select id="sourcing-depth" value={depth} onChange={(e) => setDepth(e.target.value as Run["depth"])}>
          <option value="bank">{t("depthBank")}</option>
          <option value="standard">{t("depthStandard")}</option>
        </Select>
        {depth === "standard" && <p className="text-sm text-muted-foreground">{t("depthStandardHint")}</p>}
      </div>
      {depth === "standard" && (
        <fieldset className="grid gap-1">
          <legend className="mb-1 text-sm font-medium">{t("whereTitle")}</legend>
          {view.sources.map((c) => (
            <label key={c.key} className={cn("flex min-h-11 items-start gap-3 rounded-md px-2 py-2", c.needs ? "text-muted-foreground" : "cursor-pointer hover:bg-surface-subtle")}>
              <input type="checkbox" className="mt-0.5 size-4 accent-primary" disabled={!!c.needs} checked={!c.needs && picked.includes(c.key)}
                onChange={() => setPicked((p) => (p.includes(c.key) ? p.filter((k) => k !== c.key) : [...p, c.key]))} />
              <span className="grid gap-0.5">
                <span className="text-sm font-medium">{t(`sourceName.${c.key}`)}</span>
                <span className="text-xs text-muted-foreground">
                  {c.needs ? t(`needs.${c.needs}`) : c.recommended ? t("suggested") : t("notSuggested")}
                </span>
              </span>
            </label>
          ))}
        </fieldset>
      )}
      <Fairness flags={view.brief.fairness_flags} />
      {cost !== null && (
        <div className="grid gap-1 rounded-md border bg-surface-subtle p-3 text-sm">
          <p className="font-medium">{t("costTitle")}</p>
          <p className="text-muted-foreground">{view.estimate.ai ? t("costAi", { cost: money }) : t("costNone")}</p>
        </div>
      )}
    </FormSheet>
  );
}

function RunProgress({ run }: { run: Run }) {
  const t = useTranslations("sourcing");
  const c = run.stage_counts;
  const steps: [string, number | undefined][] = [
    ["bank", c.bank_found],
    ...(run.depth === "standard" ? [["external", c.external_found] as [string, number | undefined]] : []),
    ["scored", c.scored],
    ["reranked", c.reranked],
  ];
  return (
    <section role="status" aria-live="polite" className="grid gap-2 rounded-lg border bg-surface p-4">
      <h2 className="flex items-center gap-2 text-sm font-medium">
        <LoaderIcon className="size-4 animate-spin text-ai motion-reduce:animate-none" aria-hidden />
        {t("progressTitle")}
      </h2>
      <ol className="grid gap-1 text-sm">
        {steps.map(([key, n]) => (
          <li key={key} className={cn("flex items-center gap-2", n === undefined && "text-subtle-foreground")}>
            {n === undefined ? <CircleDashedIcon className="size-4" aria-hidden /> : <CheckIcon className="size-4 text-success" aria-hidden />}
            {n === undefined ? t(`step.${key}Waiting`) : t(`step.${key}`, { count: n })}
          </li>
        ))}
      </ol>
    </section>
  );
}

function Results({
  run,
  matches,
  learned,
  reload,
  onAccepted,
  onFindMore,
}: {
  run: Run;
  matches: Match[];
  learned: boolean;
  reload: () => Promise<void>;
  onAccepted: () => void;
  onFindMore?: (r: Run) => void;
}) {
  const t = useTranslations("sourcing");
  const [rejecting, setRejecting] = useState<Match | null>(null);
  const [bulk, setBulk] = useState(false);
  const [finding, setFinding] = useState(false);

  async function findMore() {
    setFinding(true);
    const { data, error } = await api.POST("/sourcing/runs/{run_id}/more", { params: { path: { run_id: run.id } } });
    setFinding(false);
    if (!data) return toast.error(t(`errors.${errorCode(error)}`));
    onFindMore?.(data);
  }
  const more = onFindMore && (
    <Button variant="ai" onClick={() => void findMore()} disabled={finding}>
      <SparklesIcon aria-hidden />
      {t("findMore")}
    </Button>
  );
  if (!matches.length)
    return (
      <div className="grid gap-3">
        <EmptyState icon={SparklesIcon} title={t("noMatchesTitle")} body={t("noMatchesBody")} action={more} />
      </div>
    );

  // A decision can re-rank the rest (§7.6), so read the list again after each one.
  async function decide(m: Match, decision: Match["decision"], reason?: Reason, undo = true) {
    const { data, error } = await api.POST("/sourcing/matches/{match_id}/decision", { params: { path: { match_id: m.id } }, body: { decision, reason: reason ?? null } });
    if (!data) return toast.error(t(`errors.${errorCode(error)}`));
    await reload();
    if (decision === "accepted" || m.decision === "accepted") onAccepted();
    if (undo && decision !== "pending")
      toast.success(t(`decided.${decision}`, { name: m.full_name }), {
        action: { label: t("undo"), onClick: () => void decide(data, "pending", undefined, false) },
      });
  }

  async function acceptMany(body: { top: number | null; min_score: number | null }) {
    const { data, error } = await api.POST("/sourcing/runs/{run_id}/accept", { params: { path: { run_id: run.id } }, body });
    if (!data) return toast.error(t(`errors.${errorCode(error)}`));
    setBulk(false);
    await reload();
    onAccepted();
    const ids = data.match_ids;
    if (!ids.length) return toast.info(t("bulk.none"));
    toast.success(t("bulk.done", { count: ids.length }), {
      duration: 10_000,
      action: {
        label: t("undo"),
        onClick: () =>
          void api.POST("/sourcing/runs/{run_id}/accept/undo", { params: { path: { run_id: run.id } }, body: { match_ids: ids } }).then(async ({ data: back, error: e }) => {
            if (!back) return toast.error(t(`errors.${errorCode(e)}`));
            await reload();
            onAccepted();
          }),
      },
    });
  }

  const pending = matches.filter((m) => m.decision === "pending" && !m.in_pipeline).length;
  return (
    <section className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="grid gap-0.5">
          <h2 className="text-sm font-medium">
            {t("resultsTitle", { count: matches.length })}
            {!run.ai_used && <span className="ms-2 font-normal text-muted-foreground">{t("rulesOnly")}</span>}
          </h2>
          {learned && (
            <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
              <SlidersHorizontalIcon className="size-3.5 shrink-0" aria-hidden />
              {t("learned")}
            </p>
          )}
        </div>
        {pending > 0 && (
          <Button variant="secondary" onClick={() => setBulk(true)}>
            <CheckCheckIcon aria-hidden />
            {t("bulk.open")}
          </Button>
        )}
      </div>
      <ol className="grid gap-3">
        {matches.map((m) => (
          <MatchCard key={m.id} m={m} onDecide={(d) => (d === "rejected" ? setRejecting(m) : void decide(m, d))} />
        ))}
      </ol>
      {more && (
        <div className="grid justify-items-center gap-2 rounded-lg border border-dashed p-4 text-center">
          <p className="text-sm text-muted-foreground">{t("findMoreBody")}</p>
          {more}
        </div>
      )}
      {rejecting && <RejectSheet m={rejecting} onClose={() => setRejecting(null)} onReject={(r) => { setRejecting(null); void decide(rejecting, "rejected", r); }} />}
      {bulk && <BulkSheet pending={pending} onClose={() => setBulk(false)} onAccept={async (b) => void (await acceptMany(b))} />}
    </section>
  );
}

// Accept top N, or everyone at or above a score (§7.1 step 7). One action, undo for 10 seconds.
function BulkSheet({ pending, onClose, onAccept }: { pending: number; onClose: () => void; onAccept: (b: { top: number | null; min_score: number | null }) => Promise<void> }) {
  const t = useTranslations("sourcing");
  const [mode, setMode] = useState<"top" | "score">("top");
  const [top, setTop] = useState(Math.min(10, pending));
  const [score, setScore] = useState(70);
  const [busy, setBusy] = useState(false);
  return (
    <FormSheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={t("bulk.title")}
      description={t("bulk.body", { count: pending })}
      submitLabel={t("bulk.submit")}
      pending={busy}
      onSubmit={(e) => {
        e.preventDefault();
        setBusy(true);
        void onAccept(mode === "top" ? { top, min_score: null } : { top: null, min_score: score }).finally(() => setBusy(false));
      }}
    >
      <fieldset className="grid gap-3">
        <legend className="sr-only">{t("bulk.title")}</legend>
        <label className="flex min-h-11 flex-wrap items-center gap-2 text-sm md:min-h-9">
          <input type="radio" name="bulk" checked={mode === "top"} onChange={() => setMode("top")} className="size-4 accent-primary" />
          {t("bulk.top")}
          <Input type="number" aria-label={t("bulk.topCount")} min={1} max={pending} value={top} disabled={mode !== "top"} onChange={(e) => setTop(Math.max(1, Math.min(pending, Number(e.target.value) || 1)))} className="w-20" />
        </label>
        <label className="flex min-h-11 flex-wrap items-center gap-2 text-sm md:min-h-9">
          <input type="radio" name="bulk" checked={mode === "score"} onChange={() => setMode("score")} className="size-4 accent-primary" />
          {t("bulk.score")}
          <Input type="number" aria-label={t("bulk.minScore")} min={0} max={100} value={score} disabled={mode !== "score"} onChange={(e) => setScore(Math.max(0, Math.min(100, Number(e.target.value) || 0)))} className="w-20" />
        </label>
      </fieldset>
      <p className="text-sm text-muted-foreground">{t("bulk.note")}</p>
    </FormSheet>
  );
}


function MatchCard({ m, onDecide }: { m: Match; onDecide: (d: Match["decision"]) => void }) {
  const t = useTranslations("sourcing");
  const locale = useLocale();
  const where = [m.current_title, m.current_company, m.location && placeLabel(m.location, locale)].filter(Boolean).join(" · ");
  return (
    <li className={cn("grid gap-3 rounded-lg border bg-surface p-4", m.decision === "rejected" && "opacity-70")}>
      <div className="flex items-start justify-between gap-3">
        <div className="grid min-w-0 gap-0.5">
          <Link href={`/candidates/${m.candidate_id}`} className="font-medium break-words hover:underline">
            <span className="text-subtle-foreground tabular-nums">#{m.rank}</span> {m.full_name}
          </Link>
          {where && <p className="text-sm break-words text-muted-foreground">{where}</p>}
          {m.sources.some((x) => x !== "bank") && (
            <p className="text-xs text-muted-foreground">
              {t("foundOn", { sources: m.sources.filter((x) => x !== "bank").map((x) => t(`source.${x}`)).join(", ") })}
            </p>
          )}
        </div>
        <p className="grid shrink-0 justify-items-end">
          <span className="text-xl font-semibold tabular-nums">{m.final_score}</span>
          <span className="text-xs text-muted-foreground">{t("score")}</span>
        </p>
      </div>
      <CoverageChips coverage={m.coverage} label={t("coverage")} />
      <ClashNote clashes={m.clashes} />
      {m.llm_score === null ? (
        <p className="text-xs text-muted-foreground">{t("noExplanation")}</p>
      ) : (
        <div className="grid gap-2 rounded-md bg-ai-soft p-3 text-sm sm:grid-cols-2">
          {m.reasons.length > 0 && (
            <div className="grid gap-1">
              <p className="flex items-center gap-1 text-xs font-medium text-ai">
                <SparklesIcon className="size-3.5" aria-hidden />
                {t("reasons")}
              </p>
              <ul className="grid list-disc gap-0.5 ps-4">
                {m.reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </div>
          )}
          {m.concerns.length > 0 && (
            <div className="grid gap-1">
              <p className="text-xs font-medium text-muted-foreground">{t("concerns")}</p>
              <ul className="grid list-disc gap-0.5 ps-4">
                {m.concerns.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {m.decision === "pending" ? (
          <>
            <Button size="sm" onClick={() => onDecide("accepted")} disabled={m.in_pipeline}>
              <CheckIcon aria-hidden />
              {m.in_pipeline ? t("inPipeline") : t("accept")}
            </Button>
            <Button size="sm" variant="secondary" onClick={() => onDecide("saved")}>
              <BookmarkIcon aria-hidden />
              {t("save")}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => onDecide("rejected")}>
              <XIcon aria-hidden />
              {t("reject")}
            </Button>
          </>
        ) : (
          <>
            <span className="text-sm font-medium">{m.decision === "rejected" && m.decision_reason ? t("rejectedFor", { reason: t(`reason.${m.decision_reason}`) }) : t(`state.${m.decision}`)}</span>
            <Button size="sm" variant="ghost" onClick={() => onDecide("pending")}>
              {t("undo")}
            </Button>
          </>
        )}
      </div>
    </li>
  );
}

function RejectSheet({ m, onClose, onReject }: { m: Match; onClose: () => void; onReject: (r: Reason) => void }) {
  const t = useTranslations("sourcing");
  const [reason, setReason] = useState<Reason>("missing_skill");
  return (
    <FormSheet open onOpenChange={(o) => !o && onClose()} title={t("rejectTitle", { name: m.full_name })} description={t("rejectBody")} submitLabel={t("reject")} pending={false} onSubmit={(e) => { e.preventDefault(); onReject(reason); }}>
      <fieldset className="grid gap-1">
        <legend className="mb-1 text-sm font-medium">{t("reasonLabel")}</legend>
        {REASONS.map((r) => (
          <label key={r} className="flex min-h-11 items-center gap-2 text-sm md:min-h-9">
            <input type="radio" name="reason" value={r} checked={reason === r} onChange={() => setReason(r)} className="size-4 accent-primary" />
            {t(`reason.${r}`)}
          </label>
        ))}
      </fieldset>
    </FormSheet>
  );
}
