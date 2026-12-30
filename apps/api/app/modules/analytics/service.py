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
    MemberActivity,
    MyRun,
    MyWork,
    Openings,
    SourceHires,
    SourceRow,
    StageTime,
    WorkspaceDashboard,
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
        runs = sourcing.run_stats(s, [job_id], since, until)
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


def _in(at: datetime | None, since: datetime | None, until: datetime | None) -> bool:
    return at is not None and (since is None or at >= since) and (until is None or at < until)


def _avg_days(spans: list[float]) -> float | None:
    return round(statistics.fmean(spans) / DAY, 1) if spans else None


def workspace_dashboard(current: CurrentSession, since: datetime | None, until: datetime | None,
                        bu_id: UUID | None = None, team_id: UUID | None = None,
                        owner_id: UUID | None = None) -> WorkspaceDashboard:
    """Open jobs, time to fill and hire, offers, pipeline health, who did what, and the
    Talent Bank (PRD §11.3), over the jobs the member can see."""
    with tenant_session(_tenant(current, "dashboards.view")) as s:
        jobs = workspace.scoped_jobs(s, current, bu_id, team_id, owner_id)
        ids = [j.id for j in jobs]
        moves = workspace.pipeline_moves(s, ids)
        health = workspace.health(s, ids)
        runs = sourcing.run_stats(s, ids, since, until)
        growth = bank.growth(s, since, until)
        names = identity.names(s, list({m.moved_by for m in moves if m.moved_by}))

    hired_at: dict[UUID, datetime] = {}
    offered: set[UUID] = set()
    outcome = {m.entry_id: m for m in moves}
    people: dict[UUID, MemberActivity] = {}
    for m in moves:
        if m.to_type == "hired":
            hired_at.setdefault(m.entry_id, m.moved_at)
        if m.to_type == "offer" and _in(m.moved_at, since, until):
            offered.add(m.entry_id)
        if m.moved_by and _in(m.moved_at, since, until):
            p = people.setdefault(m.moved_by, MemberActivity(
                user_id=m.moved_by, name=names.get(m.moved_by, ""), added=0, moved=0, hired=0))
            p.added += m.is_add
            p.moved += not m.is_add
            p.hired += m.to_type == "hired" and hired_at[m.entry_id] == m.moved_at
    hires = [e for e, at in hired_at.items() if _in(at, since, until)]
    declined = [e for e in offered
                if e not in hired_at and outcome[e].outcome in ("rejected", "withdrawn")]
    accepted = [e for e in offered if e in hired_at]
    by_source: dict[str, int] = {}
    for e in hires:
        by_source[outcome[e].source] = by_source.get(outcome[e].source, 0) + 1
    filled = [j for j in jobs if j.status == "closed_filled" and _in(j.closed_at, since, until)]
    return WorkspaceDashboard(
        open_jobs=sum(j.status == "open" for j in jobs),
        on_hold_jobs=sum(j.status == "on_hold" for j in jobs),
        filled_jobs=len(filled),
        time_to_fill_days=_avg_days([(j.closed_at - j.created_at).total_seconds()
                                     for j in filled if j.closed_at]),
        hires=len(hires),
        time_to_hire_days=_avg_days([(hired_at[e] - outcome[e].added_at).total_seconds()
                                     for e in hires]),
        offers=len(offered),
        offer_acceptance=(len(accepted) / (len(accepted) + len(declined))
                          if accepted or declined else None),
        health=health,
        people=sorted(people.values(), key=lambda p: (-p.moved - p.added, p.name)),
        hires_by_source=[SourceHires(source=k, hired=v)  # type: ignore[arg-type]
                         for k, v in sorted(by_source.items(), key=lambda kv: -kv[1])],
        sourcing=runs, bank=growth)
