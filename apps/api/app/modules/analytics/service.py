"""Dashboards and the Home screen (PRD §11). The module's only entry point.

It reads through the other modules' services and works the numbers out here. Metrics use
stage types, so they hold for every process a workspace builds.
"""

import statistics
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.tenant import tenant_session
from app.modules.analytics.schemas import (
    BankPoint,
    Breakdown,
    DueCandidate,
    FunnelStage,
    JobDashboard,
    JobRow,
    Kpis,
    Layout,
    LayoutIn,
    LayoutUpdate,
    MemberActivity,
    MyRun,
    MyWork,
    Openings,
    SourceRow,
    StageTime,
    TrendPoint,
    TypeStep,
    Unit,
    WaitCell,
    WorkspaceDashboard,
)
from app.modules.bank import service as bank
from app.modules.identity import service as identity
from app.modules.identity.service import CurrentSession, Forbidden, NotFound
from app.modules.sourcing import service as sourcing
from app.modules.taxonomy import service as taxonomy
from app.modules.workspace import service as workspace
from app.modules.workspace.schemas import (
    EntryHistory,
    Health,
    PipelineMove,
    SavedView,
    ScopedJob,
    Stage,
)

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


STEPS = ("sourced", "screening", "assessment", "interview", "offer", "hired")
WAIT_TYPES = ("sourced", "screening", "assessment", "interview", "offer")


def _kpis(moves: list[PipelineMove], jobs: list[ScopedJob], since: datetime | None,
          until: datetime | None) -> Kpis:
    hired_at: dict[UUID, datetime] = {}
    offered: set[UUID] = set()
    last = {m.entry_id: m for m in moves}
    for m in moves:
        if m.to_type == "hired":
            hired_at.setdefault(m.entry_id, m.moved_at)
        if m.to_type == "offer" and _in(m.moved_at, since, until):
            offered.add(m.entry_id)
    hires = [e for e, at in hired_at.items() if _in(at, since, until)]
    declined = [e for e in offered
                if e not in hired_at and last[e].outcome in ("rejected", "withdrawn")]
    accepted = [e for e in offered if e in hired_at]
    filled = [j for j in jobs if j.status == "closed_filled" and _in(j.closed_at, since, until)]
    return Kpis(
        filled_jobs=len(filled),
        time_to_fill_days=_avg_days([(j.closed_at - j.created_at).total_seconds()
                                     for j in filled if j.closed_at]),
        hires=len(hires),
        time_to_hire_days=_avg_days([(hired_at[e] - last[e].added_at).total_seconds()
                                     for e in hires]),
        offers=len(offered),
        offer_acceptance=(len(accepted) / (len(accepted) + len(declined))
                          if accepted or declined else None))


def _unit(since: datetime | None, until: datetime) -> Unit:
    span = None if since is None else (until - since).days
    return "month" if span is None or span > 200 else "week" if span > 45 else "day"


def _start(at: datetime, unit: Unit) -> datetime:
    day = at.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    if unit == "week":
        return day - timedelta(days=day.weekday())
    return day.replace(day=1) if unit == "month" else day


def _starts(first: datetime, last: datetime, unit: Unit) -> list[datetime]:
    out, at = [], _start(first, unit)
    while at <= last:
        out.append(at)
        at = (at.replace(year=at.year + at.month // 12, month=at.month % 12 + 1)
              if unit == "month" else at + timedelta(days=7 if unit == "week" else 1))
    return out


def workspace_dashboard(current: CurrentSession, since: datetime | None, until: datetime | None,
                        bu_id: UUID | None = None, team_id: UUID | None = None,
                        owner_id: UUID | None = None, job_id: UUID | None = None,
                        event_id: UUID | None = None) -> WorkspaceDashboard:
    """How hiring is going over the jobs the member can see (PRD §11.3): the headline numbers
    against the period before, a trend, the funnel by stage type, sources, match scores, where
    candidates wait, open jobs, who did what, and the Talent Bank."""
    now = datetime.now(UTC)
    end = until or now
    unit = _unit(since, end)
    with tenant_session(_tenant(current, "dashboards.view")) as s:
        jobs = workspace.scoped_jobs(s, current, bu_id, team_id, owner_id, job_id, event_id)
        ids = [j.id for j in jobs]
        moves = workspace.pipeline_moves(s, ids)
        load = workspace.stage_load(s, ids)
        runs = sourcing.run_stats(s, ids, since, until)
        growth = bank.growth(s, since, until)
        before, added_per = bank.added_per(s, unit, since, until)
        names = identity.names(s, list({m.moved_by for m in moves if m.moved_by}))
        due = workspace.due_entries(s, current, SHOWN, ids)
        who = {k: v.full_name for k, v in bank.cards(s, [d.candidate_id for d in due]).items()}
        added_ids: dict[UUID, list[UUID]] = {}
        for m in moves:
            if m.is_add and _in(m.added_at, since, until):
                added_ids.setdefault(m.job_id, []).append(m.candidate_id)
        scores = [0] * 10
        # shortcut: scores each job's new candidates on read, one job at a time; store the
        # score on the pipeline entry (DATA_MODEL match_score) when workspaces run 100s of jobs.
        for jid, entries in added_ids.items():
            job = workspace.visible_job(s, current, jid)
            for sc in sourcing.job_scores(s, job, entries).values():
                scores[min(sc.score // 10, 9)] += 1

    kpis = _kpis(moves, jobs, since, until)
    previous = None if since is None else _kpis(moves, jobs, since - (end - since), since)
    by_entry: dict[UUID, list[PipelineMove]] = {}
    for m in moves:
        by_entry.setdefault(m.entry_id, []).append(m)
    hired_at = {e: next(m.moved_at for m in ms if m.to_type == "hired")
                for e, ms in by_entry.items() if any(m.to_type == "hired" for m in ms)}

    # Trend: adds, first offers and hires per day, week or month.
    first = since or min((m.moved_at for m in moves), default=None)
    trend = {at: TrendPoint(start=at, added=0, offers=0, hires=0)
             for at in (_starts(first, end, unit) if first else [])}
    for e, ms in by_entry.items():
        points = [(ms[0].added_at, "added"),
                  *([(m.moved_at, "offers") for m in ms if m.to_type == "offer"][:1]),
                  *([(hired_at[e], "hires")] if e in hired_at else [])]
        for at, key in points:
            if _in(at, since, until) and (pt := trend.get(_start(at, unit))):
                setattr(pt, key, getattr(pt, key) + 1)

    # Funnel, sources: candidates added in the range, by the furthest stage type reached.
    new = [ms for ms in by_entry.values() if _in(ms[0].added_at, since, until)]
    rank = {t: i for i, t in enumerate(STEPS)}
    furthest = [max((rank[m.to_type] for m in ms if m.to_type in rank), default=0) for ms in new]
    funnel: list[TypeStep] = []
    for i, t in enumerate(STEPS):
        reached = sum(f >= i for f in furthest)
        prev = funnel[-1].reached if funnel else None
        funnel.append(TypeStep(type=t, reached=reached, conversion=None if prev is None
                               else (reached / prev if prev else 0.0)))
    sources: dict[str, SourceRow] = {}
    for ms, f in zip(new, furthest, strict=True):
        row = sources.setdefault(ms[0].source, SourceRow(source=ms[0].source, added=0,
                                                         advanced=0, hired=0))
        row.added += 1
        row.advanced += f > 0
        row.hired += ms[-1].outcome == "hired"

    # Waits: finished stays per job and stage type that ended in the range.
    stays: dict[tuple[UUID, str], list[float]] = {}
    for ms in by_entry.values():
        for a, b in zip(ms, ms[1:], strict=False):
            if a.to_type != b.to_type and _in(b.moved_at, since, until):
                stays.setdefault((a.job_id, a.to_type), []).append(
                    (b.moved_at - a.moved_at).total_seconds())
    loads = {(x.job_id, x.type): x for x in load}
    hired_in: dict[UUID, int] = {}
    for e in hired_at:
        jid = by_entry[e][0].job_id
        hired_in[jid] = hired_in.get(jid, 0) + 1
    added_in: dict[UUID, int] = {}
    for ms in by_entry.values():
        added_in[ms[0].job_id] = added_in.get(ms[0].job_id, 0) + 1
    rows = []
    for j in jobs:
        if j.status == "draft":
            continue
        cells = [WaitCell(type=t, avg_days=_avg_days(stays.get((j.id, t), [])),
                          active=(x.active if (x := loads.get((j.id, t))) else 0),
                          overdue=(x.overdue if x else 0)) for t in WAIT_TYPES]
        mine = [x for x in load if x.job_id == j.id]
        rows.append(JobRow(job_id=j.id, title=j.title, status=j.status,
                           days_open=((j.closed_at or now) - j.created_at).days,
                           openings=j.openings, added=added_in.get(j.id, 0),
                           hired=hired_in.get(j.id, 0), active=sum(x.active for x in mine),
                           overdue=sum(x.overdue for x in mine), waits=cells))
    rows.sort(key=lambda r: (-r.overdue, -r.active, r.title.lower()))

    # Where: the same jobs by place and by business unit.
    place_names = {k: p.name for k, p in
                   taxonomy.get_places(list({p for j in jobs for p in j.place_ids})).items()}
    unit_names = {u.id: u.name for u in identity.list_business_units(current)}
    places: dict[str, Breakdown] = {}
    units: dict[str, Breakdown] = {}
    by_job = {j.id: j for j in jobs}
    for jr in rows:
        sj = by_job[jr.job_id]
        groups = [(places, str(p), place_names.get(p, "")) for p in sj.place_ids]
        groups.append((units, str(sj.bu_id), unit_names.get(sj.bu_id, "")))
        for into, key, name in groups:
            bd = into.setdefault(key, Breakdown(id=key, name=name, jobs=0, active=0, hired=0))
            bd.jobs += 1
            bd.active += jr.active
            bd.hired += jr.hired

    people: dict[UUID, MemberActivity] = {}
    for m in moves:
        if m.moved_by and _in(m.moved_at, since, until):
            p = people.setdefault(m.moved_by, MemberActivity(
                user_id=m.moved_by, name=names.get(m.moved_by, ""), added=0, moved=0, hired=0))
            p.added += m.is_add
            p.moved += not m.is_add
            p.hired += m.to_type == "hired" and hired_at[m.entry_id] == m.moved_at

    bank_trend, total = [], before
    counts = dict(added_per)
    bank_first = since or (added_per[0][0] if added_per else None)
    for at in (_starts(bank_first, end, unit) if bank_first else []):
        total += counts.get(at, 0)
        bank_trend.append(BankPoint(start=at, added=counts.get(at, 0), total=total))

    return WorkspaceDashboard(
        **kpis.model_dump(), previous=previous,
        open_jobs=sum(j.status == "open" for j in jobs),
        on_hold_jobs=sum(j.status == "on_hold" for j in jobs),
        health=Health(active=sum(x.active for x in load), overdue=sum(x.overdue for x in load)),
        unit=unit, trend=list(trend.values()), funnel=funnel,
        sources=sorted(sources.values(), key=lambda r: -r.added), scores=scores, jobs=rows,
        places=sorted(places.values(), key=lambda b: (-b.active, b.name)),
        units=sorted(units.values(), key=lambda b: (-b.active, b.name)),
        due=[DueCandidate(**d.model_dump(), candidate_name=who.get(d.candidate_id, ""))
             for d in due],
        people=sorted(people.values(), key=lambda p: (-p.moved - p.added, p.name)),
        sourcing=runs, bank=growth, bank_trend=bank_trend)


# --- Saved dashboard layouts (saved views with scope 'dashboard') --------------------------

def _layouts(current: CurrentSession, views: list[SavedView]) -> list[Layout]:
    return [Layout(id=v.id, name=v.name, widgets=v.filters.get("widgets", []),
                   shared_team_id=v.shared_team_id, mine=v.owner_id == current.user_id)
            for v in views]


def layouts(current: CurrentSession) -> list[Layout]:
    with tenant_session(_tenant(current, "dashboards.view")) as s:
        return _layouts(current, workspace.list_views(s, current, "dashboard"))


def save_layout(current: CurrentSession, body: LayoutIn) -> Layout:
    with tenant_session(_tenant(current, "dashboards.view")) as s:
        view_id = workspace.create_view(
            s, current, "dashboard", body.name,
            {"widgets": [w.model_dump() for w in body.widgets]}, False, body.shared_team_id)
        return next(x for x in _layouts(current, workspace.list_views(s, current, "dashboard"))
                    if x.id == view_id)


def update_layout(current: CurrentSession, layout_id: UUID, body: LayoutUpdate) -> None:
    changes: dict[str, Any] = {}
    sent = body.model_fields_set
    if "name" in sent and body.name:
        changes["name"] = body.name
    if "widgets" in sent and body.widgets:
        changes["filters"] = {"widgets": [w.model_dump() for w in body.widgets]}
    if "shared_team_id" in sent:
        changes["shared_team_id"] = body.shared_team_id
    with tenant_session(_tenant(current, "dashboards.view")) as s:
        _dashboard_view(s, current, layout_id)
        workspace.update_view(s, current, layout_id, changes)


def delete_layout(current: CurrentSession, layout_id: UUID) -> None:
    with tenant_session(_tenant(current, "dashboards.view")) as s:
        _dashboard_view(s, current, layout_id)
        workspace.delete_view(s, current, layout_id)


def _dashboard_view(s: Session, current: CurrentSession, layout_id: UUID) -> None:
    """A layout id must name a dashboard view, not a saved search."""
    if not any(v.id == layout_id for v in workspace.list_views(s, current, "dashboard")):
        raise NotFound
