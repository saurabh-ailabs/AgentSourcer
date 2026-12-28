"""Workspace: recruitment processes now; jobs and events later. The module's only entry point."""

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core.tenant import tenant_session
from app.modules.identity import service as identity
from app.modules.identity.service import Access, CurrentSession, Forbidden, NotFound
from app.modules.workspace.schemas import (
    Process,
    ProcessCreate,
    ProcessIn,
    Stage,
    StageIn,
    Status,
    Template,
)
from app.modules.workspace.templates import BLANK, BY_KEY, TEMPLATES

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
    return Process(id=r.id, name=r.name, description=r.description, visibility=r.visibility,
                   bu_id=r.bu_id, team_id=r.team_id, owner_id=r.owner_id, version=r.version,
                   stages=_stages(s, r.current_version_id), can_edit=_edits(a, r, permitted),
                   archived=r.archived_at is not None, updated_at=r.updated_at)


def list_templates() -> list[Template]:
    return TEMPLATES


def list_processes(current: CurrentSession) -> list[Process]:
    a = identity.access(current)
    permitted = identity.has_permission(current, "processes.edit")
    with tenant_session(_tenant(current)) as s:
        rows = s.execute(text(_SELECT + " WHERE p.archived_at IS NULL ORDER BY lower(p.name)"))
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
                 stages: list[StageIn]) -> UUID:
    version_id = uuid7()
    s.execute(text("INSERT INTO workspace.process_versions (id, tenant_id, process_id, version,"
                   " created_by) VALUES (:id, :t, :p, (SELECT coalesce(max(version), 0) + 1"
                   " FROM workspace.process_versions WHERE process_id = :p), :u)"),
              {"id": version_id, "t": current.tenant_id, "p": process_id, "u": current.user_id})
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
    return version_id


def _share_target_exists(s: Session, fn: Any) -> Any:
    try:
        with s.begin_nested():
            return fn()
    except IntegrityError:
        raise NotFound from None  # the business unit or team isn't in this workspace


def create_process(current: CurrentSession, body: ProcessCreate) -> Process:
    if not identity.has_permission(current, "processes.edit"):
        raise Forbidden
    if body.template is not None and body.template not in BY_KEY:
        raise NotFound
    stages = BY_KEY[body.template].stages if body.template else BLANK
    process_id = uuid7()
    with tenant_session(_tenant(current)) as s:
        _share_target_exists(s, lambda: s.execute(
            text("INSERT INTO workspace.processes (id, tenant_id, name, visibility, bu_id,"
                 " team_id, owner_id) VALUES (:id, :t, :n, :vis, :b, :tm, :o)"),
            {"id": process_id, "t": current.tenant_id, "n": body.name.strip(),
             "vis": body.visibility, "b": body.bu_id, "tm": body.team_id,
             "o": current.user_id}))
        _new_version(s, current, process_id, stages)
        identity.audit(s, current, "process.created", "process", process_id,
                       {"template": body.template or "blank"})
    return get_process(current, process_id)


def _structure(stages: list[Stage] | list[StageIn]) -> list[dict[str, Any]]:
    return [StageIn.model_validate(st.model_dump(exclude={"id"})).model_dump(
        exclude={"statuses": {"__all__": {"id"}}}) for st in stages]


def save_process(current: CurrentSession, process_id: UUID, body: ProcessIn) -> Process:
    """Saves details and sharing; a changed stage list becomes a new version."""
    a = identity.access(current)
    permitted = identity.has_permission(current, "processes.edit")
    with tenant_session(_tenant(current)) as s:
        r = _load(s, a, process_id)
        if not _edits(a, r, permitted) or r.archived_at is not None:
            raise Forbidden
        _share_target_exists(s, lambda: s.execute(
            text("UPDATE workspace.processes SET name = :n, description = :d, visibility = :vis,"
                 " bu_id = :b, team_id = :tm, updated_at = now() WHERE id = :id"),
            {"id": process_id, "n": body.name.strip(), "d": (body.description or "").strip()
             or None, "vis": body.visibility, "b": body.bu_id, "tm": body.team_id}))
        if _structure(_stages(s, r.current_version_id)) != _structure(body.stages):
            _new_version(s, current, process_id, body.stages)
        identity.audit(s, current, "process.updated", "process", process_id)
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

