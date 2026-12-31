"""Workspace: recruitment processes and jobs; events later. The module's only entry point."""

import json
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core import events
from app.core.tenant import tenant_session
from app.modules.identity import service as identity
from app.modules.identity.service import Access, Conflict, CurrentSession, Forbidden, NotFound
from app.modules.taxonomy import service as taxonomy
from app.modules.workspace.schemas import (
    CandidateEntry,
    Clash,
    DetailField,
    DueEntry,
    EntryHistory,
    Event,
    EventField,
    EventHistoryEntry,
    EventIn,
    EventRef,
    Health,
    HistoryEntry,
    Job,
    JobBasics,
    JobField,
    JobHistoryEntry,
    JobIn,
    JobProcess,
    MoveIn,
    MyEvent,
    MyJob,
    Note,
    PipelineEntry,
    PipelineMove,
    Process,
    ProcessIn,
    ProcessStatus,
    SavedView,
    ScopedJob,
    Source,
    Stage,
    StageChange,
    StageIn,
    StageLoad,
    Status,
    Template,
)
from app.modules.workspace.templates import TEMPLATES

# --- Processes (PRD §6.3) ----------------------------------------------------------------
# Seen by: the owner, whole-workspace access, and whoever it is shared with (the workspace,
# a business unit and its sub-units, or a team). Edited with processes.edit by the owner or
# by someone whose data access covers where it is shared.


def _sees(a: Access, p: Any) -> bool:
    return (a.scope == "tenant" or p.owner_id == a.user_id or p.visibility == "tenant"
            or (p.visibility == "bu" and (p.bu_id in a.home_bu_ids or p.bu_id in a.bu_ids))
            or (p.visibility == "team" and p.team_id in a.team_ids))


def _edits(a: Access, p: Any, permitted: bool) -> bool:
    return permitted and (
        a.scope == "tenant" or p.owner_id == a.user_id
        or (a.scope == "bu" and p.visibility == "bu" and p.bu_id in a.bu_ids)
        or (a.scope == "team" and p.visibility == "team" and p.team_id in a.team_ids))


def _stages(s: Session, version_id: UUID) -> list[Stage]:
    rows = s.execute(text(
        "SELECT st.id, st.name, st.type, st.color, st.sla_days, su.id AS status_id,"
        " su.name AS status_name, su.category, su.is_default FROM workspace.stages st"
        " JOIN workspace.statuses su ON su.stage_id = st.id"
        " WHERE st.process_version_id = :v ORDER BY st.position, su.position"),
        {"v": version_id}).all()
    stages: dict[UUID, Stage] = {}
    for r in rows:
        if r.id not in stages:
            stages[r.id] = Stage.model_construct(id=r.id, name=r.name, type=r.type,
                                                 color=r.color, sla_days=r.sla_days,
                                                 statuses=[])
        stages[r.id].statuses.append(Status(id=r.status_id, name=r.status_name,
                                            category=r.category, is_default=r.is_default))
    return list(stages.values())


_SELECT = ("SELECT p.id, p.name, p.description, p.visibility, p.bu_id, p.team_id, p.owner_id,"
           " p.archived_at, p.updated_at, p.current_version_id, v.version"
           " FROM workspace.processes p"
           " JOIN workspace.process_versions v ON v.id = p.current_version_id")


def _process(s: Session, a: Access, permitted: bool, r: Any) -> Process:
    job_count: int = s.execute(text(
        "SELECT count(*) FROM workspace.jobs j JOIN workspace.process_versions v"
        " ON v.id = j.process_version_id WHERE v.process_id = :p"), {"p": r.id}).scalar_one()
    status: ProcessStatus = ("archived" if r.archived_at else "in_use" if job_count
                             else "unused")
    return Process(id=r.id, name=r.name, description=r.description, visibility=r.visibility,
                   bu_id=r.bu_id, team_id=r.team_id, owner_id=r.owner_id, version=r.version,
                   stages=_stages(s, r.current_version_id), can_edit=_edits(a, r, permitted),
                   archived=r.archived_at is not None, status=status, job_count=job_count,
                   updated_at=r.updated_at)


def list_templates() -> list[Template]:
    return TEMPLATES


def list_processes(current: CurrentSession) -> list[Process]:
    a = identity.access(current)
    permitted = identity.has_permission(current, "processes.edit")
    with tenant_session(_tenant(current)) as s:
        rows = s.execute(text(_SELECT + " ORDER BY lower(p.name)"))
        return [_process(s, a, permitted, r) for r in rows if _sees(a, r)]


def _load(s: Session, a: Access, process_id: UUID) -> Any:
    r = s.execute(text(_SELECT + " WHERE p.id = :id"), {"id": process_id}).first()
    if r is None or not _sees(a, r):
        raise NotFound
    return r


def get_process(current: CurrentSession, process_id: UUID) -> Process:
    a = identity.access(current)
    permitted = identity.has_permission(current, "processes.edit")
    with tenant_session(_tenant(current)) as s:
        return _process(s, a, permitted, _load(s, a, process_id))


def _tenant(current: CurrentSession) -> UUID:
    if current.tenant_id is None:
        raise Forbidden
    return current.tenant_id


def _new_version(s: Session, current: CurrentSession, process_id: UUID,
                 stages: list[StageIn]) -> int:
    version_id = uuid7()
    version: int = s.execute(text(
        "INSERT INTO workspace.process_versions (id, tenant_id, process_id, version,"
        " created_by) VALUES (:id, :t, :p, (SELECT coalesce(max(version), 0) + 1"
        " FROM workspace.process_versions WHERE process_id = :p), :u) RETURNING version"),
        {"id": version_id, "t": current.tenant_id, "p": process_id,
         "u": current.user_id}).scalar_one()
    for position, stage in enumerate(stages):
        stage_id = uuid7()
        s.execute(text("INSERT INTO workspace.stages (id, tenant_id, process_version_id, name,"
                       " position, type, color, sla_days) VALUES (:id, :t, :v, :n, :pos, :ty,"
                       " :c, :sla)"),
                  {"id": stage_id, "t": current.tenant_id, "v": version_id,
                   "n": stage.name.strip(), "pos": position, "ty": stage.type, "c": stage.color,
                   "sla": stage.sla_days})
        for i, status in enumerate(stage.statuses):
            s.execute(text("INSERT INTO workspace.statuses (id, tenant_id, stage_id, name,"
                           " position, category, is_default) VALUES (:id, :t, :st, :n, :pos,"
                           " :c, :d)"),
                      {"id": uuid7(), "t": current.tenant_id, "st": stage_id,
                       "n": status.name.strip(), "pos": i, "c": status.category,
                       "d": status.is_default})
    s.execute(text("UPDATE workspace.processes SET current_version_id = :v, updated_at = now()"
                   " WHERE id = :p"), {"v": version_id, "p": process_id})
    return version


def _refs_exist(s: Session, fn: Any) -> Any:
    try:
        with s.begin_nested():
            return fn()
    except IntegrityError:
        raise NotFound from None  # a referenced row (unit, team, person, place...) isn't there


def create_process(current: CurrentSession, body: ProcessIn) -> Process:
    """Called once, when the user first saves; templates are copied in the browser."""
    if not identity.has_permission(current, "processes.edit"):
        raise Forbidden
    process_id = uuid7()
    with tenant_session(_tenant(current)) as s:
        _refs_exist(s, lambda: s.execute(
            text("INSERT INTO workspace.processes (id, tenant_id, name, description, visibility,"
                 " bu_id, team_id, owner_id) VALUES (:id, :t, :n, :d, :vis, :b, :tm, :o)"),
            {"id": process_id, "t": current.tenant_id, "n": body.name.strip(),
             "d": (body.description or "").strip() or None, "vis": body.visibility,
             "b": body.bu_id, "tm": body.team_id, "o": current.user_id}))
        version = _new_version(s, current, process_id, body.stages)
        identity.audit(s, current, "process.created", "process", process_id,
                       {"version": str(version)})
    return get_process(current, process_id)


def _structure(stages: list[Stage] | list[StageIn]) -> list[dict[str, Any]]:
    return [StageIn.model_validate(st.model_dump(exclude={"id"})).model_dump(
        exclude={"statuses": {"__all__": {"id"}}}) for st in stages]


def save_process(current: CurrentSession, process_id: UUID, body: ProcessIn) -> Process:
    """Saves details and sharing; a changed stage list becomes a new version."""
    a = identity.access(current)
    permitted = identity.has_permission(current, "processes.edit")
    with tenant_session(_tenant(current)) as s:
        # Two saves at once would both take "highest version + 1": the second waits here.
        s.execute(text("SELECT 1 FROM workspace.processes WHERE id = :id FOR UPDATE"),
                  {"id": process_id})
        r = _load(s, a, process_id)
        if not _edits(a, r, permitted) or r.archived_at is not None:
            raise Forbidden
        _refs_exist(s, lambda: s.execute(
            text("UPDATE workspace.processes SET name = :n, description = :d, visibility = :vis,"
                 " bu_id = :b, team_id = :tm, updated_at = now() WHERE id = :id"),
            {"id": process_id, "n": body.name.strip(), "d": (body.description or "").strip()
             or None, "vis": body.visibility, "b": body.bu_id, "tm": body.team_id}))
        checks: list[tuple[DetailField, bool]] = [
            ("name", r.name != body.name.strip()),
            ("description", (r.description or "") != (body.description or "").strip()),
            ("sharing", (r.visibility, r.bu_id, r.team_id)
             != (body.visibility, body.bu_id, body.team_id))]
        fields = [f for f, changed in checks if changed]
        meta = {"fields": ",".join(fields)} if fields else {}
        if _structure(_stages(s, r.current_version_id)) != _structure(body.stages):
            meta["version"] = str(_new_version(s, current, process_id, body.stages))
        # Field keys and a version number only: names stay out of the audit log.
        if meta:
            identity.audit(s, current, "process.updated", "process", process_id, meta)
    return get_process(current, process_id)


def set_archived(current: CurrentSession, process_id: UUID, archived: bool) -> None:
    """Archive instead of delete: jobs will keep pointing at the process."""
    a = identity.access(current)
    permitted = identity.has_permission(current, "processes.edit")
    with tenant_session(_tenant(current)) as s:
        r = _load(s, a, process_id)
        if not _edits(a, r, permitted):
            raise Forbidden
        s.execute(text("UPDATE workspace.processes SET archived_at = CASE WHEN :a THEN now()"
                       " END WHERE id = :id"), {"a": archived, "id": process_id})
        identity.audit(s, current, "process.archived" if archived else "process.restored",
                       "process", process_id)



def _diff(old: list[Stage], new: list[Stage]) -> list[StageChange]:
    """Stage changes between two versions, matched by stage name."""
    before = {st.name: st for st in old}
    after = {st.name: st for st in new}
    changes = [StageChange(kind="added", stage=n) for n in after if n not in before]
    changes += [StageChange(kind="removed", stage=n) for n in before if n not in after]
    changes += [StageChange(kind="changed", stage=n) for n in after
                if n in before and _structure([before[n]]) != _structure([after[n]])]
    if [n for n in before if n in after] != [n for n in after if n in before]:
        changes.append(StageChange(kind="reordered"))
    return changes


def history(current: CurrentSession, process_id: UUID) -> list[HistoryEntry]:
    """Who changed what and when, newest first; stage changes come from the saved versions."""
    a = identity.access(current)
    with tenant_session(_tenant(current)) as s:
        _load(s, a, process_id)
        versions: dict[int, UUID] = dict(s.execute(text(
            "SELECT version, id FROM workspace.process_versions WHERE process_id = :p"),
            {"p": process_id}).all())
        entries = []
        for e in identity.object_history(s, "process", process_id):
            version = int(e.metadata["version"]) if "version" in e.metadata else None
            changes = (_diff(_stages(s, versions[version - 1]), _stages(s, versions[version]))
                       if version and version - 1 in versions else [])
            fields = [f for f in e.metadata.get("fields", "").split(",") if f]
            entries.append(HistoryEntry.model_validate({
                "at": e.at, "actor_name": e.actor_name, "version": version, "fields": fields,
                "action": e.action.removeprefix("process."), "changes": changes}))
        return entries[::-1]


# --- Jobs (PRD §6.1) ---------------------------------------------------------------------
# Seen by: whole-workspace access; a BU scope sees its units' jobs; everyone sees the jobs of
# teams they're in (PRD §3.3) and jobs they own or manage (hiring manager). Edited with
# jobs.edit by anyone who sees it, into a unit and team within their reach.

_JOB = ("SELECT j.*, p.id AS process_id, p.name AS process_name, v.version,"
        " lv.version AS latest_version FROM workspace.jobs j"
        " JOIN workspace.process_versions v ON v.id = j.process_version_id"
        " JOIN workspace.processes p ON p.id = v.process_id"
        " JOIN workspace.process_versions lv ON lv.id = p.current_version_id"
        " WHERE ")
# Who sees a job: whole-workspace access, its owner, its unit or team, or a hiring manager.
_JOB_SEES = ("(:all OR j.owner_id = :me OR j.bu_id = ANY(:bus) OR j.team_id = ANY(:teams)"
             " OR EXISTS (SELECT 1 FROM workspace.job_members m WHERE m.job_id = j.id"
             " AND m.user_id = :me))")
_JOB += _JOB_SEES
_GROUPS: dict[JobField, tuple[str, ...]] = {
    "title": ("title",), "description": ("description",), "experience": ("exp_min", "exp_max"),
    "work_mode": ("work_mode",), "locations": ("locations",), "openings": ("openings",),
    "salary": ("salary_min", "salary_max", "salary_currency"), "status": ("status",),
    "target_date": ("target_date",), "bu": ("bu_id",), "team": ("team_id",),
    "owner": ("owner_id",), "hiring_managers": ("hiring_manager_ids",),
    "skills": ("must_skills", "nice_skills"), "qualifications": ("education", "certifications"),
    "process": ("process",), "instructions": ("additional_instructions",)}


def _scope_params(a: Access) -> dict[str, Any]:
    return {"all": a.scope == "tenant", "me": a.user_id,
            "bus": list(a.bu_ids) if a.scope == "bu" else [],
            "teams": list(a.team_ids)}


def _jobs(s: Session, current: CurrentSession, where: str, params: dict[str, Any]) -> list[Job]:
    """Jobs the member can see, with their places, skills, qualifications and managers."""
    a = identity.access(current)
    rows = s.execute(text(_JOB + where + " ORDER BY j.updated_at DESC"),
                     {**_scope_params(a), **params}).all()
    ids = [r.id for r in rows]
    locs = s.execute(text("SELECT job_id, place_id FROM workspace.job_locations"
                          " WHERE job_id = ANY(:ids) ORDER BY position"), {"ids": ids}).all()
    skills = s.execute(text("SELECT job_id, skill_id, importance FROM workspace.job_skills"
                            " WHERE job_id = ANY(:ids) ORDER BY position"), {"ids": ids}).all()
    quals = s.execute(text("SELECT job_id, kind, label FROM workspace.job_qualifications"
                           " WHERE job_id = ANY(:ids) ORDER BY position"), {"ids": ids}).all()
    managers = s.execute(text("SELECT job_id, user_id FROM workspace.job_members WHERE job_id ="
                              " ANY(:ids) AND role = 'hiring_manager' ORDER BY user_id"),
                         {"ids": ids}).all()
    events = s.execute(text(
        "SELECT ej.job_id, e.id, e.name FROM workspace.event_jobs ej JOIN workspace.events e"
        " ON e.id = ej.event_id WHERE ej.job_id = ANY(:ids) AND " + _EVENT_SEES
        + " ORDER BY lower(e.name)"), {**_scope_params(a), "ids": ids}).all()
    places = taxonomy.get_places([x.place_id for x in locs])
    skill_by_id = taxonomy.get_skills([x.skill_id for x in skills])
    editor = identity.has_permission(current, "jobs.edit")
    pay = identity.has_permission(current, "salary.view")
    # Jobs share a few process versions, so each version's stages are read once.
    stages = {v: _stages(s, v) for v in {r.process_version_id for r in rows}}

    def num(v: Any) -> float | None:
        return None if v is None else float(v)

    return [Job(
        id=r.id, title=r.title, title_id=r.title_id, description=r.description,
        exp_min=num(r.exp_min), exp_max=num(r.exp_max), work_mode=r.work_mode,
        locations=[places[x.place_id] for x in locs if x.job_id == r.id],
        openings=r.openings, salary_visible=pay,
        salary_min=num(r.salary_min) if pay else None,
        salary_max=num(r.salary_max) if pay else None,
        salary_currency=r.salary_currency if pay else None,
        status=r.status, target_date=r.target_date, bu_id=r.bu_id, team_id=r.team_id,
        owner_id=r.owner_id,
        hiring_manager_ids=[m.user_id for m in managers if m.job_id == r.id],
        must_skills=[skill_by_id[x.skill_id] for x in skills
                     if x.job_id == r.id and x.importance == "must"],
        nice_skills=[skill_by_id[x.skill_id] for x in skills
                     if x.job_id == r.id and x.importance == "nice"],
        education=[q.label for q in quals if q.job_id == r.id and q.kind == "education"],
        certifications=[q.label for q in quals
                        if q.job_id == r.id and q.kind == "certification"],
        process=JobProcess(id=r.process_id, name=r.process_name, version=r.version,
                           latest_version=r.latest_version, stages=stages[r.process_version_id]),
        events=[EventRef(id=x.id, name=x.name) for x in events if x.job_id == r.id],
        additional_instructions=r.additional_instructions, can_edit=editor,
        created_at=r.created_at, updated_at=r.updated_at, closed_at=r.closed_at)
        for r in rows]


def list_jobs(current: CurrentSession, process_id: UUID | None = None,
              event_id: UUID | None = None) -> list[Job]:
    # shortcut: no paging or search yet; add them when a workspace has a few hundred jobs.
    with tenant_session(_tenant(current)) as s:
        return _jobs(s, current, " AND (CAST(:p AS uuid) IS NULL OR p.id = :p)"
                     " AND (CAST(:e AS uuid) IS NULL OR EXISTS (SELECT 1 FROM"
                     " workspace.event_jobs ej WHERE ej.job_id = j.id AND ej.event_id = :e))",
                     {"p": process_id, "e": event_id})


def _job(s: Session, current: CurrentSession, job_id: UUID) -> Job:
    found = _jobs(s, current, " AND j.id = :id", {"id": job_id})
    if not found:
        raise NotFound
    return found[0]



def job_basics(s: Session, job_ids: list[UUID]) -> list[JobBasics]:
    """Jobs as the public sees them (careers page), whoever asks; the caller picks which."""
    rows = s.execute(text(
        "SELECT id, title, description, exp_min, exp_max, work_mode, status, owner_id,"
        " updated_at FROM workspace.jobs WHERE id = ANY(:ids) ORDER BY updated_at DESC"),
        {"ids": job_ids}).all()
    locs = s.execute(text("SELECT job_id, place_id FROM workspace.job_locations"
                          " WHERE job_id = ANY(:ids) ORDER BY position"), {"ids": job_ids}).all()
    places = taxonomy.get_places([x.place_id for x in locs])
    return [JobBasics(**{**r._mapping, "exp_min": None if r.exp_min is None else float(r.exp_min),
                         "exp_max": None if r.exp_max is None else float(r.exp_max)},
                      locations=[places[x.place_id] for x in locs if x.job_id == r.id])
            for r in rows]

_NAMED = {"job": "SELECT id, title AS name FROM workspace.jobs",
          "process": "SELECT id, name FROM workspace.processes",
          "event": "SELECT id, name FROM workspace.events"}


def object_names(s: Session, kind: str, ids: list[UUID]) -> dict[UUID, str]:
    """Names of this module's items (job, process, event) for the audit log, whoever asks."""
    if kind not in _NAMED or not ids:
        return {}
    rows = s.execute(text(_NAMED[kind] + " WHERE id = ANY(:ids)"), {"ids": ids}).all()
    return {r.id: r.name for r in rows}


def get_job(current: CurrentSession, job_id: UUID) -> Job:
    with tenant_session(_tenant(current)) as s:
        return _job(s, current, job_id)


def _check_placement(current: CurrentSession, a: Access, body: JobIn) -> None:
    """The unit and team must be in the member's reach, and the team in that unit."""
    if not (a.scope == "tenant" or body.bu_id in a.bu_ids | a.home_bu_ids):
        raise Forbidden
    if body.team_id is None:
        return
    team = next((t for t in identity.list_teams(current) if t.id == body.team_id), None)
    if team is None or team.bu_id not in (None, body.bu_id):
        raise NotFound
    if not (body.team_id in a.team_ids or a.reaches_team(body.team_id, body.bu_id)):
        raise Forbidden


def _write_job(s: Session, current: CurrentSession, job_id: UUID, body: JobIn,
               version_id: UUID, salary: tuple[Any, Any, Any], insert: bool) -> None:
    title = " ".join(body.title.split())
    values = {
        "id": job_id, "t": current.tenant_id, "title": title,
        "title_id": body.title_id or taxonomy.title_by_label(title),
        "description": (body.description or "").strip() or None, "exp_min": body.exp_min,
        "exp_max": body.exp_max, "work_mode": body.work_mode, "openings": body.openings,
        "salary_min": salary[0], "salary_max": salary[1], "salary_currency": salary[2],
        "status": body.status, "target_date": body.target_date, "bu_id": body.bu_id,
        "team_id": body.team_id, "owner_id": body.owner_id or current.user_id,
        "process_version_id": version_id,
        "additional_instructions": (body.additional_instructions or "").strip() or None}
    cols = [k for k in values if k not in ("id", "t")]
    closed = "CASE WHEN :status LIKE 'closed%' THEN {} END"
    if insert:
        sql = (f"INSERT INTO workspace.jobs (id, tenant_id, created_by, closed_at,"
               f" {', '.join(cols)}) VALUES (:id, :t, :me, {closed.format('now()')},"
               f" :{', :'.join(cols)})")
    else:
        sets = ", ".join(f"{c} = :{c}" for c in cols)
        sql = (f"UPDATE workspace.jobs SET {sets}, updated_at = now(),"
               f" closed_at = {closed.format('coalesce(closed_at, now())')} WHERE id = :id")
    t = current.tenant_id

    def write() -> None:
        s.execute(text(sql), {**values, "me": current.user_id})
        for table in ("job_locations", "job_skills", "job_qualifications", "job_members"):
            s.execute(text(f"DELETE FROM workspace.{table} WHERE job_id = :id"), {"id": job_id})
        for i, place in enumerate(dict.fromkeys(body.location_ids)):
            s.execute(text("INSERT INTO workspace.job_locations (tenant_id, job_id, place_id,"
                           " position) VALUES (:t, :j, :p, :i)"),
                      {"t": t, "j": job_id, "p": place, "i": i})
        skills = [(x, "must") for x in dict.fromkeys(body.must_skill_ids)]
        skills += [(x, "nice") for x in dict.fromkeys(body.nice_skill_ids)]
        for i, (skill, importance) in enumerate(skills):
            s.execute(text("INSERT INTO workspace.job_skills (tenant_id, job_id, skill_id,"
                           " importance, position) VALUES (:t, :j, :s, :imp, :i)"),
                      {"t": t, "j": job_id, "s": skill, "imp": importance, "i": i})
        quals = [("education", x) for x in body.education]
        quals += [("certification", x) for x in body.certifications]
        for i, (kind, label) in enumerate(quals):
            s.execute(text("INSERT INTO workspace.job_qualifications (id, tenant_id, job_id, kind,"
                           " label, position) VALUES (:id, :t, :j, :k, :l, :i)"),
                      {"id": uuid7(), "t": t, "j": job_id, "k": kind, "l": label.strip(),
                       "i": i})
        for user in dict.fromkeys(body.hiring_manager_ids):
            s.execute(text("INSERT INTO workspace.job_members (tenant_id, job_id, user_id, role)"
                           " VALUES (:t, :j, :u, 'hiring_manager')"),
                      {"t": t, "j": job_id, "u": user})

    _refs_exist(s, write)


def _pick_process(s: Session, a: Access, process_id: UUID) -> UUID:
    """The current version of a process the member can see; archived ones can't be picked."""
    p = _load(s, a, process_id)
    if p.archived_at is not None:
        raise Conflict("process_archived")
    version: UUID = p.current_version_id
    return version


def create_job(current: CurrentSession, body: JobIn) -> Job:
    if not identity.has_permission(current, "jobs.edit"):
        raise Forbidden
    a = identity.access(current)
    _check_placement(current, a, body)
    salary = ((body.salary_min, body.salary_max, body.salary_currency)
              if identity.has_permission(current, "salary.view") else (None, None, None))
    job_id = uuid7()
    with tenant_session(_tenant(current)) as s:
        _write_job(s, current, job_id, body, _pick_process(s, a, body.process_id), salary,
                   insert=True)
        identity.audit(s, current, "job.created", "job", job_id, {"status": body.status})
        return _job(s, current, job_id)


def save_job(current: CurrentSession, job_id: UUID, body: JobIn) -> Job:
    """Saves the whole job. It stays on its process version unless another process is picked;
    without salary.view the salary is kept as it was."""
    a = identity.access(current)
    with tenant_session(_tenant(current)) as s:
        before = _job(s, current, job_id)
        if not before.can_edit:
            raise Forbidden
        if (body.bu_id, body.team_id) != (before.bu_id, before.team_id):
            _check_placement(current, a, body)
        version_id = (s.execute(text("SELECT process_version_id FROM workspace.jobs"
                                     " WHERE id = :id"), {"id": job_id}).scalar_one()
                      if body.process_id == before.process.id
                      else _pick_process(s, a, body.process_id))
        salary = ((body.salary_min, body.salary_max, body.salary_currency)
                  if before.salary_visible else tuple(s.execute(text(
                      "SELECT salary_min, salary_max, salary_currency FROM workspace.jobs"
                      " WHERE id = :id"), {"id": job_id}).one()))
        _write_job(s, current, job_id, body, version_id, salary, insert=False)
        after = _job(s, current, job_id)
        old, new = before.model_dump(), after.model_dump()
        fields = [f for f, keys in _GROUPS.items() if any(old[k] != new[k] for k in keys)]
        # Field keys and the status only: no titles, names or salaries in the audit log.
        if fields:
            meta = {"fields": ",".join(fields)}
            if "status" in fields:
                meta["status"] = after.status
            identity.audit(s, current, "job.updated", "job", job_id, meta)
        return after


def job_history(current: CurrentSession, job_id: UUID) -> list[JobHistoryEntry]:
    """Who changed what and when, newest first."""
    with tenant_session(_tenant(current)) as s:
        _job(s, current, job_id)
        return [JobHistoryEntry.model_validate({
            "at": e.at, "actor_name": e.actor_name, "action": e.action.removeprefix("job."),
            "fields": [f for f in e.metadata.get("fields", "").split(",") if f],
            "status": e.metadata.get("status")})
            for e in identity.object_history(s, "job", job_id)][::-1]


# --- Events (PRD §6.2) -------------------------------------------------------------------
# Seen by: whole-workspace access; a BU scope sees events of its units; everyone sees events
# of teams they're in and events they own. Edited with events.edit by anyone who sees it.
# An event shows only the jobs the member can see; its job count includes all of them.

_EVENT_SEES = (
    "(:all OR e.owner_id = :me OR e.team_id = ANY(:teams) OR EXISTS (SELECT 1 FROM"
    " workspace.event_bus b WHERE b.event_id = e.id AND b.bu_id = ANY(:bus)))")
_EVENT_GROUPS: dict[EventField, tuple[str, ...]] = {
    "name": ("name",), "description": ("description",), "type": ("type",),
    "dates": ("start_date", "end_date"), "locations": ("locations",), "units": ("bu_ids",),
    "owner": ("owner_id",), "team": ("team_id",), "process": ("default_process_id",),
    "status": ("status",)}


def _events(s: Session, current: CurrentSession, where: str, params: dict[str, Any]
            ) -> list[Event]:
    a = identity.access(current)
    rows = s.execute(text(
        "SELECT e.*, (SELECT count(*) FROM workspace.event_jobs ej WHERE ej.event_id = e.id)"
        " AS job_count FROM workspace.events e WHERE " + _EVENT_SEES + where
        + " ORDER BY e.status = 'closed', e.start_date NULLS LAST, lower(e.name)"),
        {**_scope_params(a), **params}).all()
    ids = [r.id for r in rows]
    locs = s.execute(text("SELECT event_id, place_id FROM workspace.event_locations"
                          " WHERE event_id = ANY(:ids) ORDER BY position"), {"ids": ids}).all()
    bus = s.execute(text("SELECT event_id, bu_id FROM workspace.event_bus"
                         " WHERE event_id = ANY(:ids) ORDER BY bu_id"), {"ids": ids}).all()
    places = taxonomy.get_places([x.place_id for x in locs])
    editor = identity.has_permission(current, "events.edit")
    return [Event(
        id=r.id, name=r.name, description=r.description, type=r.type, status=r.status,
        start_date=r.start_date, end_date=r.end_date,
        locations=[places[x.place_id] for x in locs if x.event_id == r.id],
        bu_ids=[x.bu_id for x in bus if x.event_id == r.id], owner_id=r.owner_id,
        team_id=r.team_id, default_process_id=r.default_process_id, job_count=r.job_count,
        can_edit=editor, updated_at=r.updated_at) for r in rows]


def list_events(current: CurrentSession) -> list[Event]:
    with tenant_session(_tenant(current)) as s:
        return _events(s, current, "", {})


def _event(s: Session, current: CurrentSession, event_id: UUID) -> Event:
    found = _events(s, current, " AND e.id = :id", {"id": event_id})
    if not found:
        raise NotFound
    return found[0]


def get_event(current: CurrentSession, event_id: UUID) -> Event:
    with tenant_session(_tenant(current)) as s:
        return _event(s, current, event_id)


def _check_event_placement(current: CurrentSession, a: Access, body: EventIn) -> None:
    """Units and team must be in the member's reach."""
    if a.scope != "tenant" and not set(body.bu_ids) <= a.bu_ids | a.home_bu_ids:
        raise Forbidden
    if body.team_id is None:
        return
    team = next((t for t in identity.list_teams(current) if t.id == body.team_id), None)
    if team is None:
        raise NotFound
    if not (body.team_id in a.team_ids or a.reaches_team(body.team_id, team.bu_id)):
        raise Forbidden


def _write_event(s: Session, current: CurrentSession, event_id: UUID, body: EventIn,
                 insert: bool) -> None:
    values = {
        "id": event_id, "t": current.tenant_id, "name": " ".join(body.name.split()),
        "description": (body.description or "").strip() or None, "type": body.type,
        "status": body.status, "start_date": body.start_date, "end_date": body.end_date,
        "owner_id": body.owner_id or current.user_id, "team_id": body.team_id,
        "default_process_id": body.default_process_id}
    cols = [k for k in values if k not in ("id", "t")]
    sql = (f"INSERT INTO workspace.events (id, tenant_id, created_by, {', '.join(cols)})"
           f" VALUES (:id, :t, :me, :{', :'.join(cols)})" if insert else
           f"UPDATE workspace.events SET {', '.join(f'{c} = :{c}' for c in cols)},"
           " updated_at = now() WHERE id = :id")

    def write() -> None:
        s.execute(text(sql), {**values, "me": current.user_id})
        for table in ("event_locations", "event_bus"):
            s.execute(text(f"DELETE FROM workspace.{table} WHERE event_id = :id"),
                      {"id": event_id})
        for i, place in enumerate(dict.fromkeys(body.location_ids)):
            s.execute(text("INSERT INTO workspace.event_locations (tenant_id, event_id,"
                           " place_id, position) VALUES (:t, :e, :p, :i)"),
                      {"t": current.tenant_id, "e": event_id, "p": place, "i": i})
        for bu in dict.fromkeys(body.bu_ids):
            s.execute(text("INSERT INTO workspace.event_bus (tenant_id, event_id, bu_id)"
                           " VALUES (:t, :e, :b)"),
                      {"t": current.tenant_id, "e": event_id, "b": bu})

    _refs_exist(s, write)


def create_event(current: CurrentSession, body: EventIn) -> Event:
    if not identity.has_permission(current, "events.edit"):
        raise Forbidden
    a = identity.access(current)
    _check_event_placement(current, a, body)
    event_id = uuid7()
    with tenant_session(_tenant(current)) as s:
        if body.default_process_id:
            _pick_process(s, a, body.default_process_id)
        _write_event(s, current, event_id, body, insert=True)
        identity.audit(s, current, "event.created", "event", event_id)
        return _event(s, current, event_id)


def save_event(current: CurrentSession, event_id: UUID, body: EventIn) -> Event:
    a = identity.access(current)
    with tenant_session(_tenant(current)) as s:
        before = _event(s, current, event_id)
        if not before.can_edit:
            raise Forbidden
        if (set(body.bu_ids), body.team_id) != (set(before.bu_ids), before.team_id):
            _check_event_placement(current, a, body)
        if body.default_process_id and body.default_process_id != before.default_process_id:
            _pick_process(s, a, body.default_process_id)
        _write_event(s, current, event_id, body, insert=False)
        after = _event(s, current, event_id)
        old, new = before.model_dump(), after.model_dump()
        old["bu_ids"], new["bu_ids"] = set(old["bu_ids"]), set(new["bu_ids"])
        fields = [f for f, keys in _EVENT_GROUPS.items() if any(old[k] != new[k] for k in keys)]
        if fields:
            identity.audit(s, current, "event.updated", "event", event_id,
                           {"fields": ",".join(fields)})
        return after


def set_event_job(current: CurrentSession, event_id: UUID, job_id: UUID, member: bool) -> None:
    """Adds a job to an event, or takes it out. The job itself is never changed."""
    with tenant_session(_tenant(current)) as s:
        if not _event(s, current, event_id).can_edit:
            raise Forbidden
        _job(s, current, job_id)  # a job the member can see
        if member:
            done = s.execute(text(
                "INSERT INTO workspace.event_jobs (tenant_id, event_id, job_id, position)"
                " VALUES (:t, :e, :j, (SELECT coalesce(max(position), -1) + 1 FROM"
                " workspace.event_jobs WHERE event_id = :e)) ON CONFLICT DO NOTHING RETURNING 1"),
                {"t": current.tenant_id, "e": event_id, "j": job_id}).first()
        else:
            done = s.execute(text("DELETE FROM workspace.event_jobs WHERE event_id = :e"
                                  " AND job_id = :j RETURNING 1"),
                             {"e": event_id, "j": job_id}).first()
        if done:
            # The job's id only: ids aren't personal data, titles stay out of the log.
            identity.audit(s, current, "event.job_added" if member else "event.job_removed",
                           "event", event_id, {"job": str(job_id)})


def event_history(current: CurrentSession, event_id: UUID) -> list[EventHistoryEntry]:
    with tenant_session(_tenant(current)) as s:
        _event(s, current, event_id)
        entries = identity.object_history(s, "event", event_id)
        titles = {str(j.id): j.title for j in _jobs(
            s, current, " AND j.id = ANY(:jobs)",
            {"jobs": [UUID(e.metadata["job"]) for e in entries if "job" in e.metadata]})}
        return [EventHistoryEntry.model_validate({
            "at": e.at, "actor_name": e.actor_name, "action": e.action.removeprefix("event."),
            "fields": [f for f in e.metadata.get("fields", "").split(",") if f],
            "job_title": titles.get(e.metadata.get("job", ""))}) for e in entries][::-1]


# --- Pipelines (PRD §6.3–§6.4) ---------------------------------------------------------------
# A candidate sits in a job's process at one stage and status. Functions taking a Session run
# in the caller's transaction (intake adds the candidate and the entry together).

_ENTRY = ("SELECT id, job_id, candidate_id, stage_id, status_id, outcome, source, added_at,"
          " stage_entered_at FROM workspace.pipeline_entries")
_OUTCOME = {"hired": "hired", "rejected": "rejected"}  # DATA_MODEL A.1; anything else: active


def visible_job(s: Session, current: CurrentSession, job_id: UUID) -> Job:
    """The job if the member can see it, else NotFound."""
    return _job(s, current, job_id)


def event_jobs(s: Session, current: CurrentSession, event_id: UUID) -> list[Job]:
    """The event's jobs the member can see; NotFound when the event itself isn't visible."""
    _event(s, current, event_id)
    return _jobs(s, current, " AND EXISTS (SELECT 1 FROM workspace.event_jobs ej"
                 " WHERE ej.job_id = j.id AND ej.event_id = :e)", {"e": event_id})


def remove_entry(s: Session, entry_id: UUID) -> None:
    """Take back an entry just added (undo of an import approval) with its move history."""
    s.execute(text("DELETE FROM workspace.stage_moves WHERE pipeline_entry_id = :e"),
              {"e": entry_id})
    s.execute(text("DELETE FROM workspace.pipeline_entries WHERE id = :e"), {"e": entry_id})


def _entry(s: Session, where: str, params: dict[str, Any]) -> Any:
    row = s.execute(text(_ENTRY + where), params).first()
    if row is None:
        raise NotFound
    return row


def add_to_pipeline(s: Session, current: CurrentSession, job_id: UUID, candidate_id: UUID,
                    source: Source) -> PipelineEntry:
    """Into the job's first stage at its default status (PRD §6.4)."""
    if _job(s, current, job_id).status.startswith("closed"):
        raise Conflict("job_closed")
    first = s.execute(text(
        "SELECT st.id, st.type, su.id AS status_id FROM workspace.jobs j"
        " JOIN workspace.stages st ON st.process_version_id = j.process_version_id"
        " JOIN workspace.statuses su ON su.stage_id = st.id AND su.is_default"
        " WHERE j.id = :j ORDER BY st.position LIMIT 1"), {"j": job_id}).one()
    entry_id = s.execute(text(
        "INSERT INTO workspace.pipeline_entries (id, tenant_id, job_id, candidate_id, stage_id,"
        " status_id, outcome, source, added_by) VALUES (:id, :t, :j, :c, :st, :su, :o, :src, :u)"
        " ON CONFLICT (job_id, candidate_id) DO NOTHING RETURNING id"),
        {"id": uuid7(), "t": current.tenant_id, "j": job_id, "c": candidate_id, "st": first.id,
         "su": first.status_id, "o": _OUTCOME.get(first.type, "active"), "src": source,
         "u": current.user_id}).scalar()
    if entry_id is None:
        raise Conflict("already_in_job")
    s.execute(text("INSERT INTO workspace.stage_moves (tenant_id, pipeline_entry_id, to_stage_id,"
                   " to_status_id, moved_by) VALUES (:t, :e, :st, :su, :u)"),
              {"t": current.tenant_id, "e": entry_id, "st": first.id, "su": first.status_id,
               "u": current.user_id})
    events.emit(s, "pipeline.added", job_id=job_id, candidate_id=candidate_id,
                actor_id=current.user_id, source=source)
    return PipelineEntry(**_entry(s, " WHERE id = :id", {"id": entry_id})._mapping)


def pipeline(s: Session, current: CurrentSession, job_id: UUID) -> list[PipelineEntry]:
    # shortcut: the whole pipeline at once; page it when a job holds a few thousand candidates.
    _job(s, current, job_id)
    rows = s.execute(text(_ENTRY + " WHERE job_id = :j ORDER BY added_at DESC"), {"j": job_id})
    return [PipelineEntry(**r._mapping) for r in rows]


def move(s: Session, current: CurrentSession, entry_id: UUID, body: MoveIn) -> PipelineEntry:
    """Move to a stage (and status) of the job's own process; every move is recorded."""
    if not identity.has_permission(current, "pipeline.move"):
        raise Forbidden
    e = _entry(s, " WHERE id = :id FOR UPDATE", {"id": entry_id})
    _job(s, current, e.job_id)
    to = s.execute(text(
        "SELECT st.type, st.name, su.id AS status_id FROM workspace.jobs j"
        " JOIN workspace.stages st ON st.process_version_id = j.process_version_id"
        " JOIN workspace.statuses su ON su.stage_id = st.id"
        " WHERE j.id = :j AND st.id = :st"
        "  AND (su.id = :su OR (CAST(:su AS uuid) IS NULL AND su.is_default))"),
        {"j": e.job_id, "st": body.stage_id, "su": body.status_id}).first()
    if to is None:
        raise Conflict("invalid_stage")
    if (body.stage_id, to.status_id) != (e.stage_id, e.status_id):
        s.execute(text(
            "UPDATE workspace.pipeline_entries SET stage_id = :st, status_id = :su, outcome = :o,"
            " stage_entered_at = CASE WHEN stage_id = :st THEN stage_entered_at ELSE now() END,"
            " last_activity_at = now() WHERE id = :id"),
            {"st": body.stage_id, "su": to.status_id, "o": _OUTCOME.get(to.type, "active"),
             "id": entry_id})
        if body.stage_id != e.stage_id:
            events.emit(s, "pipeline.moved", job_id=e.job_id, candidate_id=e.candidate_id,
                        actor_id=current.user_id, stage_name=to.name)
        s.execute(text(
            "INSERT INTO workspace.stage_moves (tenant_id, pipeline_entry_id, from_stage_id,"
            " from_status_id, to_stage_id, to_status_id, moved_by)"
            " VALUES (:t, :e, :fst, :fsu, :st, :su, :u)"),
            {"t": current.tenant_id, "e": entry_id, "fst": e.stage_id, "fsu": e.status_id,
             "st": body.stage_id, "su": to.status_id, "u": current.user_id})
    return PipelineEntry(**_entry(s, " WHERE id = :id", {"id": entry_id})._mapping)


_CATEGORY_ORDER = ("not_started", "in_progress", "completed")


def advance_status(s: Session, entry_id: UUID, category: str, note: str) -> bool:
    """Set the entry's status, inside its current stage, to the first one of this category
    (the candidate portal: a step done). Never moves backwards, never changes the stage, and
    does nothing when the stage has no such status. Recorded as a move by nobody."""
    e = s.execute(text(
        "SELECT e.id, e.tenant_id, e.stage_id, e.status_id, su.category FROM"
        " workspace.pipeline_entries e JOIN workspace.statuses su ON su.id = e.status_id"
        " WHERE e.id = :id FOR UPDATE OF e"), {"id": entry_id}).first()
    if e is None or e.category not in _CATEGORY_ORDER \
            or _CATEGORY_ORDER.index(category) <= _CATEGORY_ORDER.index(e.category):
        return False
    to = s.execute(text("SELECT id FROM workspace.statuses WHERE stage_id = :st"
                        " AND category = :c ORDER BY position LIMIT 1"),
                   {"st": e.stage_id, "c": category}).scalar()
    if to is None:
        return False
    s.execute(text("UPDATE workspace.pipeline_entries SET status_id = :su,"
                   " last_activity_at = now() WHERE id = :id"), {"su": to, "id": entry_id})
    s.execute(text(
        "INSERT INTO workspace.stage_moves (tenant_id, pipeline_entry_id, from_stage_id,"
        " from_status_id, to_stage_id, to_status_id, moved_by, note)"
        " VALUES (:t, :e, :st, :fsu, :st, :su, NULL, :n)"),
        {"t": e.tenant_id, "e": entry_id, "st": e.stage_id, "fsu": e.status_id, "su": to,
         "n": note})
    return True


def candidate_entries(s: Session, current: CurrentSession,
                      candidate_id: UUID) -> list[CandidateEntry]:
    """The candidate's jobs that the member can see."""
    rows = s.execute(text(
        "SELECT e.id, e.job_id, j.title AS job_title, st.name AS stage_name,"
        " st.color AS stage_color, su.name AS status_name, e.outcome, e.added_at"
        " FROM workspace.pipeline_entries e JOIN workspace.jobs j ON j.id = e.job_id"
        " JOIN workspace.stages st ON st.id = e.stage_id"
        " JOIN workspace.statuses su ON su.id = e.status_id"
        " WHERE e.candidate_id = :c AND " + _JOB_SEES + " ORDER BY e.added_at DESC"),
        {**_scope_params(identity.access(current)), "c": candidate_id}).all()
    return [CandidateEntry(**r._mapping) for r in rows]


def visible_candidate_ids(s: Session, current: CurrentSession) -> list[UUID]:
    """Candidates in any job the member can see (talent bank visibility below tenant scope)."""
    # shortcut: the whole id list in memory; turn into a join when a member's jobs hold ~50k.
    return list(s.execute(text(
        "SELECT DISTINCT e.candidate_id FROM workspace.pipeline_entries e"
        " JOIN workspace.jobs j ON j.id = e.job_id WHERE " + _JOB_SEES),
        _scope_params(identity.access(current))).scalars())


def clashes(s: Session, current: CurrentSession, candidate_ids: list[UUID],
            exclude_job: UUID | None = None) -> dict[UUID, list[Clash]]:
    """Open jobs, owned by someone else, where each candidate is still active (not hired,
    rejected or withdrawn): who else is working them (PRD §6.8). Whole workspace, on purpose:
    the warning is about jobs the member may not see. Only this tenant (RLS)."""
    if not candidate_ids:
        return {}
    rows = s.execute(text(
        "SELECT e.candidate_id, e.job_id, j.title AS job_title, st.name AS stage_name, j.owner_id"
        " FROM workspace.pipeline_entries e JOIN workspace.jobs j ON j.id = e.job_id"
        " JOIN workspace.stages st ON st.id = e.stage_id"
        " WHERE e.candidate_id = ANY(:ids) AND e.outcome = 'active'"
        "  AND j.status NOT LIKE 'closed%' AND j.owner_id <> :me"
        "  AND (CAST(:x AS uuid) IS NULL OR e.job_id <> :x)"
        " ORDER BY e.last_activity_at DESC"),
        {"ids": candidate_ids, "me": current.user_id, "x": exclude_job}).all()
    owners = identity.names(s, list({r.owner_id for r in rows}))
    out: dict[UUID, list[Clash]] = {}
    for r in rows:
        out.setdefault(r.candidate_id, []).append(Clash(
            job_id=r.job_id, job_title=r.job_title, stage_name=r.stage_name,
            owner_name=owners.get(r.owner_id, "")))
    return out


def active_job_owners(s: Session, candidate_id: UUID,
                      exclude_job: UUID) -> list[tuple[UUID, UUID]]:
    """(job, owner) for the other open jobs where the candidate is still active."""
    rows = s.execute(text(
        "SELECT j.id, j.owner_id FROM workspace.pipeline_entries e"
        " JOIN workspace.jobs j ON j.id = e.job_id WHERE e.candidate_id = :c"
        " AND e.outcome = 'active' AND j.status NOT LIKE 'closed%' AND j.id <> :x"),
        {"c": candidate_id, "x": exclude_job}).all()
    return [(r.id, r.owner_id) for r in rows]


def sla_breaches(s: Session) -> list[Any]:
    """Active candidates past their stage's time limit in open jobs (PRD §6.4 SLA):
    entry_id, job_id, candidate_id, owner_id, stage_name, since."""
    return list(s.execute(text(
        "SELECT e.id AS entry_id, e.job_id, e.candidate_id, j.owner_id, st.name AS stage_name,"
        " e.stage_entered_at AS since FROM workspace.pipeline_entries e"
        " JOIN workspace.jobs j ON j.id = e.job_id JOIN workspace.stages st ON st.id = e.stage_id"
        " WHERE e.outcome = 'active' AND j.status = 'open' AND st.sla_days IS NOT NULL"
        "  AND e.stage_entered_at < now() - make_interval(days => st.sla_days)")).all())


# --- Dashboards (PRD §11) ------------------------------------------------------------------
# shortcut: live queries over the pipeline tables; read the analytics rollups (DATA_MODEL §14.5)
# once a dashboard takes more than a second to load.

def entry_histories(s: Session, job_id: UUID, since: datetime | None,
                    until: datetime | None) -> list[EntryHistory]:
    """The job's pipeline entries added in the range, each with its stage moves. The caller
    has checked that the member can see the job."""
    rows = s.execute(text(
        "SELECT e.id, e.candidate_id, e.source, e.outcome, e.added_at, e.stage_id,"
        " e.stage_entered_at, array_agg(m.to_stage_id ORDER BY m.moved_at, m.id) AS stages,"
        " array_agg(m.moved_at ORDER BY m.moved_at, m.id) AS ats"
        " FROM workspace.pipeline_entries e"
        " LEFT JOIN workspace.stage_moves m ON m.pipeline_entry_id = e.id"
        " WHERE e.job_id = :j AND (CAST(:since AS timestamptz) IS NULL OR e.added_at >= :since)"
        "  AND (CAST(:until AS timestamptz) IS NULL OR e.added_at < :until)"
        " GROUP BY e.id"), {"j": job_id, "since": since, "until": until}).all()
    return [EntryHistory(id=r.id, candidate_id=r.candidate_id, source=r.source,
                         outcome=r.outcome, added_at=r.added_at, stage_id=r.stage_id,
                         stage_entered_at=r.stage_entered_at,
                         moves=[(st, at) for st, at in zip(r.stages, r.ats, strict=True)
                                if st is not None]) for r in rows]


_OVERDUE = "e.stage_entered_at + make_interval(days => st.sla_days)"


def scoped_jobs(s: Session, current: CurrentSession, bu_id: UUID | None, team_id: UUID | None,
                owner_id: UUID | None, job_id: UUID | None = None,
                event_id: UUID | None = None) -> list[ScopedJob]:
    """The jobs the member can see, narrowed by business unit, team, owner, job and event."""
    rows = s.execute(text(
        "SELECT j.id, j.title, j.status, j.owner_id, j.openings, j.created_at, j.closed_at,"
        " j.bu_id, ARRAY(SELECT l.place_id FROM workspace.job_locations l WHERE l.job_id = j.id"
        "  ORDER BY l.position) AS place_ids"
        " FROM workspace.jobs j WHERE " + _JOB_SEES +
        " AND (CAST(:bu AS uuid) IS NULL OR j.bu_id = :bu)"
        " AND (CAST(:team AS uuid) IS NULL OR j.team_id = :team)"
        " AND (CAST(:owner AS uuid) IS NULL OR j.owner_id = :owner)"
        " AND (CAST(:job AS uuid) IS NULL OR j.id = :job)"
        " AND (CAST(:event AS uuid) IS NULL OR EXISTS (SELECT 1 FROM workspace.event_jobs ej"
        "  WHERE ej.job_id = j.id AND ej.event_id = :event))"),
        {**_scope_params(identity.access(current)), "bu": bu_id, "team": team_id,
         "owner": owner_id, "job": job_id, "event": event_id}).all()
    return [ScopedJob(**r._mapping) for r in rows]


def pipeline_moves(s: Session, job_ids: list[UUID]) -> list[PipelineMove]:
    """Every stage move in these jobs, oldest first (the caller checked they are visible)."""
    rows = s.execute(text(
        "SELECT e.id AS entry_id, e.job_id, e.candidate_id, e.source, e.outcome, e.added_at,"
        " st.type AS to_type,"
        " m.moved_at, m.moved_by, m.from_stage_id IS NULL AS is_add"
        " FROM workspace.stage_moves m"
        " JOIN workspace.pipeline_entries e ON e.id = m.pipeline_entry_id"
        " JOIN workspace.stages st ON st.id = m.to_stage_id"
        " WHERE e.job_id = ANY(:ids) ORDER BY m.moved_at, m.id"), {"ids": job_ids}).all()
    return [PipelineMove(**r._mapping) for r in rows]


def health(s: Session, job_ids: list[UUID]) -> Health:
    """Active candidates in these jobs, and how many are past a stage's time limit."""
    r = s.execute(text(
        "SELECT count(*) AS active, count(*) FILTER (WHERE " + _OVERDUE + " < now()) AS overdue"
        " FROM workspace.pipeline_entries e JOIN workspace.stages st ON st.id = e.stage_id"
        " WHERE e.job_id = ANY(:ids) AND e.outcome = 'active'"), {"ids": job_ids}).one()
    return Health(**r._mapping)


def stage_load(s: Session, job_ids: list[UUID]) -> list[StageLoad]:
    """Active candidates per job and stage type, and how many are past the time limit."""
    rows = s.execute(text(
        "SELECT e.job_id, st.type, count(*) AS active,"
        " count(*) FILTER (WHERE " + _OVERDUE + " < now()) AS overdue"
        " FROM workspace.pipeline_entries e JOIN workspace.stages st ON st.id = e.stage_id"
        " WHERE e.job_id = ANY(:ids) AND e.outcome = 'active' GROUP BY e.job_id, st.type"),
        {"ids": job_ids}).all()
    return [StageLoad(**r._mapping) for r in rows]


def my_jobs(s: Session, current: CurrentSession) -> list[MyJob]:
    """Open and on-hold jobs the member owns, with their counts."""
    rows = s.execute(text(
        "SELECT j.id, j.title, j.status,"
        " count(e.id) FILTER (WHERE e.outcome = 'active') AS active,"
        " count(e.id) FILTER (WHERE e.added_at > now() - interval '7 days') AS new_this_week,"
        " count(e.id) FILTER (WHERE e.outcome = 'active' AND " + _OVERDUE + " < now()) AS overdue"
        " FROM workspace.jobs j LEFT JOIN workspace.pipeline_entries e ON e.job_id = j.id"
        " LEFT JOIN workspace.stages st ON st.id = e.stage_id"
        " WHERE j.owner_id = :me AND j.status IN ('open', 'on_hold')"
        " GROUP BY j.id ORDER BY j.status, j.updated_at DESC"), {"me": current.user_id}).all()
    return [MyJob(**r._mapping) for r in rows]


def due_entries(s: Session, current: CurrentSession, limit: int,
                job_ids: list[UUID] | None = None) -> list[DueEntry]:
    """Active candidates past, or within a day of, a stage's time limit: in the member's open
    jobs, or in these open jobs (the caller checked they are visible)."""
    rows = s.execute(text(
        "SELECT e.job_id, j.title AS job_title, e.candidate_id, st.name AS stage_name,"
        " " + _OVERDUE + " AS due_at, " + _OVERDUE + " < now() AS overdue"
        " FROM workspace.pipeline_entries e JOIN workspace.jobs j ON j.id = e.job_id"
        " JOIN workspace.stages st ON st.id = e.stage_id"
        " WHERE (CASE WHEN CAST(:ids AS uuid[]) IS NULL THEN j.owner_id = :me"
        "  ELSE j.id = ANY(:ids) END) AND j.status = 'open' AND e.outcome = 'active'"
        "  AND st.sla_days IS NOT NULL AND " + _OVERDUE + " < now() + interval '1 day'"
        " ORDER BY due_at LIMIT :n"), {"me": current.user_id, "ids": job_ids, "n": limit}).all()
    return [DueEntry(**r._mapping) for r in rows]


def my_events(s: Session, current: CurrentSession) -> list[MyEvent]:
    """Planned and active events the member owns."""
    rows = s.execute(text(
        "SELECT ev.id, ev.name, ev.status, ev.start_date, ev.end_date,"
        " (SELECT count(*) FROM workspace.event_jobs ej WHERE ej.event_id = ev.id) AS jobs"
        " FROM workspace.events ev WHERE ev.owner_id = :me AND ev.status <> 'closed'"
        " ORDER BY ev.start_date NULLS LAST, ev.name"), {"me": current.user_id}).all()
    return [MyEvent(**r._mapping) for r in rows]


def in_pipelines(s: Session, candidate_ids: list[UUID]) -> set[UUID]:
    """Which of these candidates are in at least one pipeline (contacts rule, DATA_MODEL §7)."""
    return set(s.execute(text("SELECT DISTINCT candidate_id FROM workspace.pipeline_entries"
                              " WHERE candidate_id = ANY(:ids)"), {"ids": candidate_ids})
               .scalars())


def remove_new_entries(s: Session, current: CurrentSession, entry_ids: list[UUID]) -> int:
    """Undo of a bulk add: remove these entries, only in jobs the member can see and only
    while nobody has moved them on (a single move: the one that created them)."""
    gone = list(s.execute(text(
        "SELECT e.id FROM workspace.pipeline_entries e JOIN workspace.jobs j ON j.id = e.job_id"
        " WHERE e.id = ANY(:ids) AND " + _JOB_SEES + " AND (SELECT count(*) FROM"
        " workspace.stage_moves m WHERE m.pipeline_entry_id = e.id) <= 1"),
        {**_scope_params(identity.access(current)), "ids": entry_ids}).scalars())
    for e in gone:
        remove_entry(s, e)
    return len(gone)


def job_candidate_ids(s: Session, job_id: UUID) -> list[UUID]:
    """Everyone already in this job's pipeline (sourcing leaves them out)."""
    return list(s.execute(text("SELECT candidate_id FROM workspace.pipeline_entries"
                               " WHERE job_id = :j"), {"j": job_id}).scalars())


def in_any_pipeline(s: Session, candidate_id: UUID) -> bool:
    return bool(s.execute(text("SELECT EXISTS (SELECT 1 FROM workspace.pipeline_entries"
                               " WHERE candidate_id = :c)"), {"c": candidate_id}).scalar())


def forget_candidate(s: Session, candidate_id: UUID) -> None:
    """Permanent delete (PRD §9.5): their pipeline entries, with stage moves and notes."""
    s.execute(text("DELETE FROM workspace.pipeline_entries WHERE candidate_id = :c"),
              {"c": candidate_id})


def add_note(s: Session, current: CurrentSession, candidate_id: UUID, body: str) -> Note:
    note_id = uuid7()
    s.execute(text("INSERT INTO workspace.notes (id, tenant_id, candidate_id, author_id, body)"
                   " VALUES (:id, :t, :c, :u, :b)"),
              {"id": note_id, "t": current.tenant_id, "c": candidate_id, "u": current.user_id,
               "b": body})
    return next(n for n in notes(s, candidate_id) if n.id == note_id)


def notes(s: Session, candidate_id: UUID) -> list[Note]:
    # shortcut: every note at once; page them when a candidate passes a few hundred.
    rows = s.execute(text("SELECT id, author_id, body, created_at FROM workspace.notes"
                          " WHERE candidate_id = :c ORDER BY created_at DESC"),
                     {"c": candidate_id}).all()
    who = identity.names(s, list({r.author_id for r in rows}))
    return [Note(id=r.id, author_id=r.author_id, author_name=who.get(r.author_id, ""),
                 body=r.body, created_at=r.created_at) for r in rows]


# --- Saved views (PRD §6.6; the talent bank's saved searches, §8.5) ----------------------

_VIEW = ("SELECT id, owner_id, scope, name, filters, shared_team_id, alert_enabled, seen_at,"
         " created_at FROM workspace.saved_views")


def _team_ok(current: CurrentSession, team_id: UUID | None) -> None:
    """A view is shared only with a team its owner is in."""
    if team_id is not None and team_id not in identity.access(current).team_ids:
        raise NotFound


def list_views(s: Session, current: CurrentSession, scope: str) -> list[SavedView]:
    teams = list(identity.access(current).team_ids)
    rows = s.execute(text(_VIEW + " WHERE scope = :sc AND (owner_id = :u OR shared_team_id ="
                          " ANY(:teams)) ORDER BY lower(name)"),
                     {"sc": scope, "u": current.user_id, "teams": teams}).mappings()
    return [SavedView(**r) for r in rows]


def create_view(s: Session, current: CurrentSession, scope: str, name: str,
                filters: dict[str, Any], alert_enabled: bool, team_id: UUID | None) -> UUID:
    _team_ok(current, team_id)
    view_id = uuid7()
    s.execute(text("INSERT INTO workspace.saved_views (id, tenant_id, owner_id, scope, name,"
                   " filters, shared_team_id, alert_enabled) VALUES (:id, :t, :u, :sc, :n,"
                   " CAST(:f AS jsonb), :team, :a)"),
              {"id": view_id, "t": current.tenant_id, "u": current.user_id, "sc": scope,
               "n": " ".join(name.split())[:80], "f": json.dumps(filters), "team": team_id,
               "a": alert_enabled})
    return view_id


def _own_view(s: Session, current: CurrentSession, view_id: UUID) -> None:
    """Only the owner changes a view; a shared one is read-only to the team (404 otherwise)."""
    if s.execute(text("SELECT 1 FROM workspace.saved_views WHERE id = :id AND owner_id = :u"),
                 {"id": view_id, "u": current.user_id}).first() is None:
        raise NotFound


def update_view(s: Session, current: CurrentSession, view_id: UUID,
                changes: dict[str, Any]) -> None:
    """changes: any of name, filters, alert_enabled, shared_team_id."""
    _own_view(s, current, view_id)
    if "shared_team_id" in changes:
        _team_ok(current, changes["shared_team_id"])
    if "name" in changes:
        changes["name"] = " ".join(changes["name"].split())[:80]
    if "filters" in changes:
        changes["filters"] = json.dumps(changes["filters"])
    for column, value in changes.items():  # column names come from the caller, never input
        cast = "CAST(:v AS jsonb)" if column == "filters" else ":v"
        s.execute(text(f"UPDATE workspace.saved_views SET {column} = {cast} WHERE id = :id"),
                  {"v": value, "id": view_id})


def delete_view(s: Session, current: CurrentSession, view_id: UUID) -> None:
    _own_view(s, current, view_id)
    s.execute(text("DELETE FROM workspace.saved_views WHERE id = :id"), {"id": view_id})


def mark_view_seen(s: Session, current: CurrentSession, view_id: UUID) -> None:
    """Alerts count from here (only the owner's opening counts)."""
    s.execute(text("UPDATE workspace.saved_views SET seen_at = now()"
                   " WHERE id = :id AND owner_id = :u"), {"id": view_id, "u": current.user_id})
