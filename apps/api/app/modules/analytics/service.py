"""Dashboards and the Home screen (PRD §11). The module's only entry point.

It reads through the other modules' services and works the numbers out here. Metrics use
stage types, so they hold for every process a workspace builds.
"""

import statistics
from datetime import UTC, datetime
from uuid import UUID

from app.core.tenant import tenant_session
from app.modules.analytics.schemas import (
    DueCandidate,
    FunnelStage,
    JobDashboard,
    MyRun,
    MyWork,
    Openings,
    SourceRow,
    StageTime,
)
from app.modules.bank import service as bank
from app.modules.identity import service as identity
from app.modules.identity.service import CurrentSession, Forbidden
from app.modules.sourcing import service as sourcing
from app.modules.workspace import service as workspace
from app.modules.workspace.schemas import EntryHistory, Stage

DAY = 86_400.0
SHOWN = 10


def _tenant(current: CurrentSession, permission: str) -> UUID:
    if current.tenant_id is None or not identity.has_permission(current, permission):
        raise Forbidden
    return current.tenant_id


def _funnel(stages: list[Stage], entries: list[EntryHistory]) -> tuple[list[FunnelStage],
                                                                       dict[UUID, int]]:
    """How far each entry got along the stages in order; a 'rejected' stage is a way out, not a
    step, so it is left out of the funnel."""
    steps = [st for st in stages if st.type != "rejected"]
    pos = {st.id: i for i, st in enumerate(steps)}
    furthest = {e.id: max((pos[x] for x in [*(m[0] for m in e.moves), e.stage_id] if x in pos),
                          default=0) for e in entries}
    out: list[FunnelStage] = []
    for i, st in enumerate(steps):
        reached = sum(f >= i for f in furthest.values())
        before = out[-1].reached if out else None
        out.append(FunnelStage(
            stage_id=st.id, name=st.name, type=st.type, reached=reached,
            now=sum(e.outcome == "active" and e.stage_id == st.id for e in entries),
            dropped=sum(e.outcome in ("rejected", "withdrawn") and furthest[e.id] == i
                        for e in entries),
            conversion=None if before is None else (reached / before if before else 0.0)))
    return out, furthest


def _times(stages: list[Stage], entries: list[EntryHistory], now: datetime) -> list[StageTime]:
    """Days spent in each stage before moving on (a status change inside a stage is not a
    move), and who is past the stage's time limit today."""
    stays: dict[UUID, list[float]] = {st.id: [] for st in stages}
    for e in entries:
        segments: list[tuple[UUID, datetime]] = []
        for stage, at in e.moves:
            if not segments or segments[-1][0] != stage:
                segments.append((stage, at))
        for (stage, start), (_, end) in zip(segments, segments[1:], strict=False):
            if stage in stays:
                stays[stage].append((end - start).total_seconds() / DAY)
    out = []
    for st in stages:
        days = stays[st.id]
        out.append(StageTime(
            stage_id=st.id, name=st.name, stays=len(days), sla_days=st.sla_days,
            avg_days=round(statistics.fmean(days), 1) if days else None,
            median_days=round(statistics.median(days), 1) if days else None,
            breaches=0 if st.sla_days is None else sum(
                e.outcome == "active" and e.stage_id == st.id
                and (now - e.stage_entered_at).total_seconds() > st.sla_days * DAY
                for e in entries)))
    return out


def job_dashboard(current: CurrentSession, job_id: UUID, since: datetime | None,
                  until: datetime | None) -> JobDashboard:
    """One job's numbers for candidates added in the range (PRD §11.1)."""
    now = datetime.now(UTC)
    with tenant_session(_tenant(current, "dashboards.view")) as s:
        job = workspace.visible_job(s, current, job_id)
        entries = workspace.entry_histories(s, job_id, since, until)
        runs = sourcing.run_stats(s, job_id, since, until)
        scored = sourcing.job_scores(s, job, [e.candidate_id for e in entries])
    stages = job.process.stages
    funnel, furthest = _funnel(stages, entries)
    sources: dict[str, SourceRow] = {}
    for e in entries:
        row = sources.setdefault(e.source, SourceRow(source=e.source, added=0, advanced=0,
                                                     hired=0))
        row.added += 1
        row.advanced += furthest[e.id] > 0
        row.hired += e.outcome == "hired"
    buckets = [0] * 10
    for sc in scored.values():
        buckets[min(sc.score // 10, 9)] += 1
    return JobDashboard(
        total=len(entries), funnel=funnel, times=_times(stages, entries, now),
        sources=sorted(sources.values(), key=lambda r: -r.added), sourcing=runs,
        openings=Openings(status=job.status, openings=job.openings,
                          hired=sum(e.outcome == "hired" for e in entries),
                          days_open=((job.closed_at or now) - job.created_at).days),
        scores=buckets)


def my_work(current: CurrentSession) -> MyWork:
    """Home (PRD §11.5): my open jobs, who needs action, my latest runs, my events."""
    with tenant_session(_tenant(current, "candidates.view")) as s:
        jobs = workspace.my_jobs(s, current)
        due = workspace.due_entries(s, current, SHOWN)
        runs = sourcing.my_runs(s, current, 5)
        events = workspace.my_events(s, current)
        names = {k: v.full_name for k, v in bank.cards(s, [d.candidate_id for d in due]).items()}
        titles = {j.id: j.title for j in workspace.job_basics(s, list({r.job_id for r in runs}))}
    return MyWork(
        jobs=jobs, events=events,
        due=[DueCandidate(**d.model_dump(), candidate_name=names.get(d.candidate_id, ""))
             for d in due],
        runs=[MyRun(**r.model_dump(), job_title=titles.get(r.job_id, "")) for r in runs],
        can_create_job=identity.has_permission(current, "jobs.edit"),
        generated_at=datetime.now(UTC))
