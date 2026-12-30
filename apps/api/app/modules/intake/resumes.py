"""Resume upload (PRD §6.4, §8.4; ARCHITECTURE §9): browser → storage → worker → candidate.

start_uploads → (browser PUTs each file) → uploaded → worker: process → a candidate in the
job's first stage when every field is sure, else "needs review" for a person to confirm.
Reached through intake.service only.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core import crypto, events, files
from app.core.tenant import tenant_session
from app.modules.bank import service as bank
from app.modules.bank.schemas import (
    CandidateIn,
    Duplicate,
    EducationRow,
    ExperienceRow,
    History,
    SkillRow,
)
from app.modules.compliance import service as compliance
from app.modules.identity import service as identity
from app.modules.identity.service import Conflict, CurrentSession, Forbidden, NotFound
from app.modules.intake import parse
from app.modules.intake.schemas import (
    AddCandidate,
    Draft,
    JobCandidate,
    LowField,
    ParseReview,
    ResumeParse,
    Upload,
    UploadsIn,
)
from app.modules.llm import service as llm
from app.modules.llm.schemas import ResumeStructure
from app.modules.sourcing import service as sourcing
from app.modules.taxonomy import service as taxonomy
from app.modules.workspace import service as workspace
from app.modules.workspace.schemas import PipelineEntry

_CONTACTS = "resume_contacts"  # encryption kind for the found email/phone, until confirmed


def _tenant(current: CurrentSession, permission: str) -> UUID:
    if current.tenant_id is None or not identity.has_permission(current, permission):
        raise Forbidden
    return current.tenant_id


def start_uploads(current: CurrentSession, job_id: UUID, body: UploadsIn) -> list[Upload]:
    """File rows and parse rows for resumes the browser is about to upload to this job."""
    tenant_id = _tenant(current, "pipeline.move")
    for f in body.files:
        if f.mime_type not in files.RESUME_TYPES:
            raise Conflict("unsupported_type")
        if f.size_bytes > files.MAX_BYTES["resume"]:
            raise Conflict("too_large")
    out = []
    with tenant_session(tenant_id) as s:
        if workspace.visible_job(s, current, job_id).status.startswith("closed"):
            raise Conflict("job_closed")
        for f in body.files:
            file_id, url = files.create(s, tenant_id, current.user_id, f.filename, f.mime_type,
                                        f.size_bytes, bytes.fromhex(f.sha256), "resume")
            parse_id = uuid7()
            s.execute(text(
                "INSERT INTO intake.resume_parses (id, tenant_id, file_id, job_id, status,"
                " created_by) VALUES (:id, :t, :f, :j, 'queued', :u)"),
                {"id": parse_id, "t": tenant_id, "f": file_id, "j": job_id,
                 "u": current.user_id})
            out.append(Upload(parse_id=parse_id, upload_url=url))
    return out


def _parse_row(s: Session, parse_id: UUID, lock: bool = False) -> Any:
    row = s.execute(text(
        "SELECT p.*, f.filename FROM intake.resume_parses p JOIN core.files f ON f.id = p.file_id"
        " WHERE p.id = :id" + (" FOR UPDATE OF p" if lock else "")), {"id": parse_id}).first()
    if row is None:
        raise NotFound
    return row


def _mine(s: Session, current: CurrentSession, parse_id: UUID, lock: bool = False) -> Any:
    """The parse if its job is visible to the member (or they uploaded it), else NotFound."""
    row = _parse_row(s, parse_id, lock)
    if row.created_by != current.user_id:
        workspace.visible_job(s, current, row.job_id)
    return row


def uploaded(current: CurrentSession, parse_id: UUID) -> ResumeParse:
    """The browser finished its PUT: check storage holds the file, then the worker takes it."""
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        row = _mine(s, current, parse_id)
        f = files.get(s, row.file_id)
        assert f is not None
        if not f.uploaded:
            try:
                files.confirm(s, f)
            except files.UploadMissing:
                raise Conflict("upload_missing") from None
        return _summaries(s, [parse_id])[0]


def _summaries(s: Session, ids: list[UUID]) -> list[ResumeParse]:
    rows = s.execute(text(
        "SELECT p.id, f.filename, p.error, p.candidate_id, p.created_at,"
        " CASE WHEN f.uploaded_at IS NULL AND p.status = 'queued' THEN 'uploading'"
        "  ELSE p.status END AS status FROM intake.resume_parses p"
        " JOIN core.files f ON f.id = p.file_id WHERE p.id = ANY(:ids)"
        " ORDER BY p.created_at DESC"), {"ids": ids}).all()
    cards = bank.cards(s, [r.candidate_id for r in rows if r.candidate_id])
    return [ResumeParse(**r._mapping, candidate_name=cards[r.candidate_id].full_name
                        if r.candidate_id in cards else None) for r in rows]


def statuses(current: CurrentSession, ids: list[UUID]) -> list[ResumeParse]:
    """For the live progress stream: the member's own uploads among these ids."""
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        mine = s.execute(text("SELECT id FROM intake.resume_parses WHERE id = ANY(:ids)"
                              " AND created_by = :u"), {"ids": ids, "u": current.user_id})
        return _summaries(s, [r.id for r in mine])


def job_parses(current: CurrentSession, job_id: UUID) -> list[ResumeParse]:
    """Uploads still open on a job: in progress, waiting for review, or failed (last 30 days)."""
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        workspace.visible_job(s, current, job_id)
        ids = s.execute(text(
            "SELECT id FROM intake.resume_parses WHERE job_id = :j AND status <> 'parsed'"
            " AND dismissed_at IS NULL AND created_at > now() - interval '30 days'"),
            {"j": job_id}).scalars().all()
        return _summaries(s, list(ids))


# --- The worker step -----------------------------------------------------------------------


def _month(v: str | None) -> date | None:
    try:
        y, m = (v or "").split("-")[:2]
        return date(int(y), int(m), 1)
    except ValueError:
        return None


def _months(experiences: list[ExperienceRow]) -> int | None:
    """Months of work, overlapping jobs counted once."""
    spans = sorted((e.start_date, e.end_date or date.today()) for e in experiences
                   if e.start_date)
    total, end = 0, None
    for a, b in spans:
        a = max(a, end) if end else a
        if b > a:
            total += (b.year - a.year) * 12 + b.month - a.month
            end = b
    return min(total, 840) if spans else None


def _history(st: ResumeStructure, body: str) -> tuple[History, bool]:
    """Keep what the resume really says (SOURCING_AI_SPEC §7.4); False if something was off."""
    sure = True
    exps = []
    for e in st.experiences[:30]:
        if not (parse.grounded(e.company, body) or parse.grounded(e.title, body)):
            sure = False
            continue
        exps.append(ExperienceRow(company_name=e.company[:200], title=e.title[:200],
                                  start_date=_month(e.start), end_date=_month(e.end),
                                  is_current=e.is_current))
    edus = [EducationRow(institution=e.institution[:200], degree=e.degree, field=e.field,
                         start_year=e.start_year, end_year=e.end_year)
            for e in st.educations[:10] if parse.grounded(e.institution, body)]
    found = taxonomy.skills_by_labels([k.label for k in st.skills[:30]])
    skills, seen = [], set()
    for k in st.skills[:30]:
        skill_id = found.get(" ".join(k.label.lower().split()))
        if skill_id and skill_id not in seen and parse.grounded(k.label, body):
            seen.add(skill_id)
            skills.append(SkillRow(skill_id=skill_id, label=k.label, raw_label=k.label[:100],
                                   evidence=k.evidence if parse.grounded(k.evidence, body)
                                   else None))
    return History(experiences=exps, educations=edus, skills=skills), sure


def _place_id(location: str | None) -> int | None:
    city = (location or "").split(",")[0].strip()
    hits = taxonomy.search_places(city, 1) if len(city) >= 2 else []
    return hits[0].id if hits else None


def _needs_person(s: Session, parse_id: UUID, status: str) -> None:
    """Tell the uploader a resume needs them: a check (needs_review) or another file (failed)."""
    r = s.execute(text("SELECT created_by, job_id FROM intake.resume_parses WHERE id = :id"),
                  {"id": parse_id}).one()
    events.emit(s, "intake.resume_finished", parse_id=parse_id, user_id=r.created_by,
                job_id=r.job_id, status=status)


def _fail(tenant_id: UUID, parse_id: UUID, code: str) -> None:
    with tenant_session(tenant_id) as s:
        s.execute(text("UPDATE intake.resume_parses SET status = 'failed', error = :e,"
                       " updated_at = now() WHERE id = :id"), {"e": code, "id": parse_id})
        _needs_person(s, parse_id, "failed")


@dataclass
class _Read:
    """What a resume file says: the fields, its contacts and which fields are unsure."""
    extracted: dict[str, Any]
    contacts: dict[str, str | None]
    low: list[LowField]
    error: str | None  # why the AI didn't run, when it didn't
    language: str | None


def _read(tenant_id: UUID, f: files.StoredFile, region: str) -> _Read | str:
    """Parse a stored resume: rules, then the AI on the redacted text. An error code if the
    file can't be read."""
    data = files.read(f)
    kind = parse.kind_of(data)
    if hashlib.sha256(data).digest() != bytes(f.sha256) or len(data) != f.size_bytes:
        return "upload_mismatch"
    if kind is None:
        return "unsupported_type"
    try:
        body = parse.extract_text(kind, data)
    except parse.ParseError as e:
        return str(e)
    except Exception:  # a broken or hostile file: never crash the worker on it
        return "unreadable"

    r = parse.rules(body, region)
    low: list[LowField] = []
    error = None
    try:
        st = llm.run(tenant_id, "resume.structure", parse.redact(body, r, region))
        assert isinstance(st, ResumeStructure)
        history, sure = _history(st, body)
        title = st.current_title if parse.grounded(st.current_title, body) else None
        company = st.current_company if parse.grounded(st.current_company, body) else None
        low += [] if sure else ["history"]
        low += ["current_title"] if st.current_title and not title else []
        low += ["current_company"] if st.current_company and not company else []
        place_id = _place_id(st.location)
        low += ["location"] if st.location and not place_id else []
        headline = st.headline
    except llm.LlmUnavailable as e:
        history, title, company, place_id, headline = History(), None, None, None, None
        low.append("ai")
        error = e.reason
    if not r.name_sure:
        low.append("full_name")
    if not (r.emails or r.phones):
        low.append("contact")
    months = _months(history.experiences)
    extracted = {
        "full_name": r.name, "current_title": title, "current_company": company,
        "headline": headline, "location_id": place_id, "links": r.links,
        "experience_years": None if months is None else round(months / 12, 1),
        "history": history.model_dump(mode="json"),
    }
    contacts = {"email": r.emails[0] if r.emails else None,
                "phone": r.phones[0] if r.phones else None}
    return _Read(extracted, contacts, low, error, parse.language(body))


def process(tenant_id: UUID, parse_id: UUID) -> None:
    """Worker: read the file, parse it, then add the candidate or ask for a review.
    Safe to run twice: only a queued parse is processed."""
    with tenant_session(tenant_id) as s:
        row = _parse_row(s, parse_id)
        f = files.get(s, row.file_id)
        region = identity.tenant_region(s)
    if row.status != "queued" or f is None or not f.uploaded:
        return
    got = _read(tenant_id, f, region)
    if isinstance(got, str):
        return _fail(tenant_id, parse_id, got)
    extracted, contacts, low = got.extracted, got.contacts, got.low
    blob, key_id = crypto.encrypt(_CONTACTS, json.dumps(contacts))

    with tenant_session(tenant_id) as s:
        if _parse_row(s, parse_id, lock=True).status != "queued":
            return
        s.execute(text(
            "UPDATE intake.resume_parses SET status = 'needs_review', error = :e, language = :l,"
            " extracted = CAST(:x AS jsonb), confidence = CAST(:c AS jsonb),"
            " contacts_encrypted = :ce, key_id = :kid, method = :m, updated_at = now()"
            " WHERE id = :id"),
            {"e": got.error, "l": got.language, "x": json.dumps(extracted),
             "c": json.dumps({"low": low}), "ce": blob, "kid": key_id,
             "m": "rules" if "ai" in low else "rules_llm", "id": parse_id})
        _needs_person(s, parse_id, "needs_review")
        if low:
            return
        # Every field is sure: add them now, unless they may already be in the bank.
        uploader = CurrentSession(session_id=parse_id, user_id=row.created_by,
                                  tenant_id=tenant_id)
        try:
            candidate = _candidate_in(extracted, contacts)
        except ValidationError:
            return
        if bank.find_duplicates(s, candidate):
            return
        try:
            _create(s, uploader, row, candidate, extracted, reviewed=False)
        except (Conflict, NotFound):  # job closed or out of the uploader's reach meanwhile
            return


def enrich(actor: CurrentSession, candidate_id: UUID, file_id: UUID) -> None:
    """Worker: a new applicant typed their name and contacts; their resume fills in the rest
    (title, company, place, experience, history) so they can be scored (PRD §6.7). Only
    grounded fields are kept, as for uploads; their own name and contacts are never changed."""
    assert actor.tenant_id
    with tenant_session(actor.tenant_id) as s:
        f = files.get(s, file_id)
        region = identity.tenant_region(s)
        name = bank.cards(s, [candidate_id]).get(candidate_id)
    if f is None or name is None or not f.uploaded:
        return
    got = _read(actor.tenant_id, f, region)
    if isinstance(got, str):
        return
    x = got.extracted
    with tenant_session(actor.tenant_id) as s:
        bank.update_candidate(s, actor, candidate_id, CandidateIn(
            full_name=name.full_name, current_title=x["current_title"],
            current_company=x["current_company"], location_id=x["location_id"],
            experience_years=x["experience_years"], links=x["links"]), "resume")
        bank.add_history(s, actor.tenant_id, candidate_id,
                         History.model_validate(x.get("history", {})))


def forget(s: Session, candidate_id: UUID) -> list[UUID]:
    """Permanent delete (PRD §9.5): the candidate's parse results; returns their files."""
    return list(s.execute(text("DELETE FROM intake.resume_parses WHERE candidate_id = :c"
                               " RETURNING file_id"), {"c": candidate_id}).scalars())


def _candidate_in(x: dict[str, Any], contacts: dict[str, str | None]) -> CandidateIn:
    return CandidateIn(full_name=x["full_name"] or "", email=contacts["email"],
                       phone=contacts["phone"], current_title=x["current_title"],
                       current_company=x["current_company"], location_id=x["location_id"],
                       experience_years=x["experience_years"], links=x["links"])


def _create(s: Session, current: CurrentSession, row: Any, candidate: CandidateIn,
            extracted: dict[str, Any], reviewed: bool) -> PipelineEntry:
    compliance.check(s, candidate)  # the auto path catches the Conflict and leaves it for review
    candidate_id = bank.create_candidate(s, current, candidate, "resume")
    bank.add_history(s, row.tenant_id, candidate_id,
                     History.model_validate(extracted.get("history", {})))
    return _finish(s, current, row, candidate_id, "candidate.created", reviewed)


def _finish(s: Session, current: CurrentSession, row: Any, candidate_id: UUID, action: str,
            reviewed: bool) -> PipelineEntry:
    """Attach the resume, put them in the job, and clear the parked contacts."""
    bank.attach_file(s, row.tenant_id, candidate_id, row.file_id)
    entry = workspace.add_to_pipeline(s, current, row.job_id, candidate_id, "resume")
    s.execute(text(
        "UPDATE intake.resume_parses SET status = 'parsed', candidate_id = :c,"
        " contacts_encrypted = NULL, key_id = NULL, reviewed_by = :rb,"
        " reviewed_at = CASE WHEN CAST(:rb AS uuid) IS NULL THEN NULL ELSE now() END,"
        " updated_at = now()"
        " WHERE id = :id"),
        {"c": candidate_id, "id": row.id, "rb": current.user_id if reviewed else None})
    identity.audit(s, current, action, "candidate", candidate_id, {"origin": "resume"})
    return entry


# --- Review --------------------------------------------------------------------------------


def _contacts(row: Any) -> dict[str, str | None]:
    if row.contacts_encrypted is None:
        return {"email": None, "phone": None}
    return dict(json.loads(crypto.decrypt(_CONTACTS, row.contacts_encrypted, row.key_id)))


def review(current: CurrentSession, parse_id: UUID) -> ParseReview:
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        row = _mine(s, current, parse_id)
        x = row.extracted or {}
        reveal = identity.has_permission(current, "contacts.view")
        c = _contacts(row) if reveal else {"email": None, "phone": None}
        loc = x.get("location_id")
        draft = Draft(full_name=x.get("full_name"), email=c["email"], phone=c["phone"],
                      current_title=x.get("current_title"),
                      current_company=x.get("current_company"),
                      location=taxonomy.get_places([loc]).get(loc) if loc else None,
                      experience_years=x.get("experience_years"), links=x.get("links", []))
        dupes: list[Duplicate] = []
        if row.status == "needs_review" and x.get("full_name"):
            try:
                dupes = bank.find_duplicates(s, _candidate_in(x, _contacts(row)))
            except ValidationError:
                pass
        f = files.get(s, row.file_id)
        if f is None:
            raise NotFound
        return ParseReview(**_summaries(s, [parse_id])[0].model_dump(), draft=draft,
                           low=(row.confidence or {}).get("low", []), duplicates=dupes,
                           history=History.model_validate(x.get("history", {})),
                           file_url=files.download_url(f, inline=True))


def confirm(current: CurrentSession, parse_id: UUID, body: AddCandidate) -> JobCandidate:
    """The recruiter checked the fields: create the candidate (or use an existing one)."""
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        row = _mine(s, current, parse_id, lock=True)
        if row.status != "needs_review":
            raise Conflict("not_reviewable")
        if body.existing_id:
            bank.owner_of(s, body.existing_id)
            candidate_id = body.existing_id
            # shortcut: an existing candidate keeps their profile; the new resume is only
            # attached. Merge the parsed history in with the profile merge step.
            entry = _finish(s, current, row, candidate_id, "candidate.resume_added", True)
        else:
            assert body.candidate
            found = bank.find_duplicates(s, body.candidate)
            if found and (not body.keep_separate or any(d.reason != "name" for d in found)):
                raise Conflict("duplicate")
            entry = _create(s, current, row, body.candidate, row.extracted or {}, True)
            candidate_id = entry.candidate_id
            bank.keep_separate(s, current, candidate_id, [d.candidate_id for d in found])
        if body.note:
            workspace.add_note(s, current, candidate_id, body.note)
        score = sourcing.job_scores(s, workspace.visible_job(s, current, entry.job_id),
                                    [candidate_id])
        clash = workspace.clashes(s, current, [candidate_id], exclude_job=entry.job_id)
        return JobCandidate(**entry.model_dump(),
                            candidate=bank.cards(s, [candidate_id])[candidate_id],
                            match=score.get(candidate_id), clashes=clash.get(candidate_id, []))


def set_dismissed(current: CurrentSession, parse_id: UUID, dismissed: bool) -> None:
    """Hide a failed or unwanted upload from the job (undo puts it back)."""
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        row = _mine(s, current, parse_id, lock=True)
        if row.status == "parsed":
            raise Conflict("not_reviewable")
        s.execute(text("UPDATE intake.resume_parses SET dismissed_at ="
                       " CASE WHEN :d THEN now() END, updated_at = now() WHERE id = :id"),
                  {"d": dismissed, "id": parse_id})


def resume_url(s: Session, candidate_id: UUID, file_id: UUID) -> str:
    """A signed download link for one of the candidate's resumes (caller checked access)."""
    f = files.get(s, file_id)
    if f is None or not bank.has_file(s, candidate_id, file_id):
        raise NotFound
    return files.download_url(f)
