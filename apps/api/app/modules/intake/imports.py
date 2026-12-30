"""Excel / CSV import (PRD §6.4; ARCHITECTURE §9): browser → storage → worker → candidates.

start → (browser PUTs the file) → uploaded → worker reads the header row and suggests a
mapping → set_mapping → worker checks every row (preview) → run → worker imports the valid
rows in chunks of 500. Rows that match someone already in the workspace (duplicate rules)
wait in import_rows for a person to approve or skip. Reached through intake.service only.
"""

import csv
import difflib
import hashlib
import io
import json
import re
import zipfile
from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Any, get_args
from uuid import UUID

import openpyxl
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core import crypto, events, files
from app.core.tenant import tenant_session
from app.modules.bank import service as bank
from app.modules.bank.schemas import CandidateIn
from app.modules.compliance import service as compliance
from app.modules.identity import service as identity
from app.modules.identity.service import Conflict, CurrentSession, Forbidden, NotFound
from app.modules.intake.resumes import _place_id
from app.modules.intake.schemas import (
    DecisionIn,
    ImportDuplicate,
    ImportField,
    ImportIn,
    ImportJob,
    ImportStarted,
    MappingIn,
    RowError,
    SheetValues,
)
from app.modules.taxonomy import service as taxonomy
from app.modules.workspace import service as workspace
from app.modules.workspace.schemas import Job

CHUNK = 500  # rows per transaction (ARCHITECTURE §9)
# shortcut: one sheet of up to 20,000 rows, read whole into memory by the worker; stream it
# and raise the cap when a workspace imports bigger sheets.
MAX_ROWS = 20_000
_ROW_KIND = "import_row"  # encryption kind for a row waiting on a duplicate decision

# Header words (lower case, letters and digits only) for each field; anything else is
# matched by closeness, then left for the recruiter to map.
_FIELDS = set(get_args(ImportField))
_SYNONYMS: dict[str, ImportField] = {}
for _field, _words in {
    "full_name": "name fullname candidatename candidate",
    "first_name": "firstname givenname first",
    "last_name": "lastname surname familyname last",
    "email": "email emailid emailaddress mail email1 emailaddress1",
    "phone": "phone mobile mobileno mobilenumber phonenumber phoneno contact contactno"
             " contactnumber cell cellphone whatsapp phone1",
    "current_title": "title jobtitle designation currenttitle currentdesignation role position",
    "current_company": "company currentcompany employer currentemployer organisation"
                       " organization currentorganisation currentorganization",
    "location": "location city currentlocation currentcity",
    "experience_years": "experience totalexperience exp totalexp yearsofexperience"
                        " experienceyears experienceinyears yoe",
    "linkedin": "linkedin linkedinurl linkedinprofile",
    "website": "website portfolio url portfoliourl personalwebsite site",
    "other_link": "link links otherlink profile profilelink profileurl github behance dribbble",
    "note": "note notes comment comments remarks",
    "job": "job jobname appliedfor positionappliedfor requisition opening",
}.items():
    for _w in _words.split():
        _SYNONYMS[_w] = _field  # type: ignore[assignment]

TEMPLATE_HEADERS = ["Full name", "Email", "Phone", "Current title", "Current company",
                    "Location", "Experience (years)", "LinkedIn", "Website", "Other link", "Note"]


class SheetError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code


def _tenant(current: CurrentSession, permission: str) -> UUID:
    if current.tenant_id is None or not identity.has_permission(current, permission):
        raise Forbidden
    return current.tenant_id


# --- Reading the sheet -------------------------------------------------------------------


def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))  # phone numbers typed as numbers come back as 9845011223.0
    if isinstance(v, datetime | date):
        return v.isoformat()[:10]
    return str(v).strip()


def read_rows(data: bytes) -> Iterator[list[str]]:
    """Every row of the first sheet (xlsx) or of a CSV, as text cells."""
    if data[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "xl/workbook.xml" not in z.namelist():
                    raise SheetError("unsupported_type")
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except (zipfile.BadZipFile, KeyError, OSError) as e:
            raise SheetError("unreadable") from e
        try:
            for row in wb.worksheets[0].iter_rows(values_only=True):
                yield [_cell(v) for v in row]
        finally:
            wb.close()
        return
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" or b"\x00" in data[:4096]:
        raise SheetError("unsupported_type")  # old .xls or another binary file
    try:
        body = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        body = data.decode("cp1252", errors="replace")
    try:
        dialect: Any = csv.Sniffer().sniff(body[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    for line in csv.reader(io.StringIO(body), dialect):
        yield [c.strip() for c in line]


def _sheet(data: bytes) -> tuple[list[str], list[tuple[int, list[str]]]]:
    """(headers, [(sheet row number, cells)]) with empty rows dropped."""
    headers: list[str] | None = None
    rows: list[tuple[int, list[str]]] = []
    for n, cells in enumerate(read_rows(data), start=1):
        if not any(cells):
            continue
        if headers is None:
            headers = cells
            continue
        rows.append((n, cells))
        if len(rows) > MAX_ROWS:
            raise SheetError("too_many_rows")
    if not headers or not rows:
        raise SheetError("empty")
    while headers and not headers[-1]:
        headers.pop()
    return headers, rows


def _norm(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", header.lower())


def _signature(headers: list[str]) -> bytes:
    return hashlib.sha256(json.dumps([_norm(h) for h in headers]).encode()).digest()


def suggest(headers: list[str], for_event: bool) -> list[ImportField | None]:
    """A field per column from known header words (then close spellings); each field once."""
    out: list[ImportField | None] = []
    used: set[str] = set()
    for h in headers:
        key = _norm(h)
        field = _SYNONYMS.get(key)
        if field is None and len(key) >= 4:
            close = difflib.get_close_matches(key, list(_SYNONYMS), n=1, cutoff=0.85)
            field = _SYNONYMS[close[0]] if close else None
        if field == "job" and not for_event or field in used:
            field = None
        if field:
            used.add(field)
        out.append(field)
    return out


# --- One row → a candidate -----------------------------------------------------------------


def _first(v: str) -> str:
    """The first of several values in one cell ("a@x.com; b@y.com")."""
    return re.split(r"[,;/|\n]", v)[0].strip()


def _years(v: str) -> float | None:
    m = re.search(r"\d+(?:\.\d+)?", v)
    return float(m.group()) if m else None


def _row(cells: list[str], mapping: list[ImportField | None]) -> dict[ImportField, str]:
    out: dict[ImportField, str] = {}
    for i, field in enumerate(mapping):
        if field and i < len(cells) and cells[i]:
            out[field] = cells[i]
    return out


def to_candidate(v: dict[ImportField, str]) -> tuple[CandidateIn | None, list[tuple[str, str]]]:
    """The row as a candidate, or the (field, code) errors that stop it."""
    name = v.get("full_name") or " ".join(x for x in (v.get("first_name"), v.get("last_name"))
                                          if x)
    if not name:
        return None, [("full_name", "required")]
    exp = _years(v["experience_years"]) if v.get("experience_years") else None
    data = {"full_name": name, "email": v.get("email") and _first(v["email"]),
            "phone": v.get("phone") and _first(v["phone"]),
            "current_title": v.get("current_title"), "current_company": v.get("current_company"),
            "location_id": _place_id(v.get("location")) if v.get("location") else None,
            "experience_years": exp,
            "links": [v[k] for k in ("linkedin", "website", "other_link") if v.get(k)]}
    try:
        return CandidateIn.model_validate(data), []
    except ValidationError as e:
        fields = {"links": "linkedin", "location_id": "location"}
        errs = []
        for err in e.errors():
            loc = str(err["loc"][0]) if err["loc"] else "row"
            errs.append((fields.get(loc, loc), "invalid"))
        return None, errs


def _jobs_by_title(jobs: list[Job]) -> dict[str, list[Job]]:
    out: dict[str, list[Job]] = {}
    for j in jobs:
        out.setdefault(j.title.strip().lower(), []).append(j)
    return out


def _job_for(v: dict[ImportField, str], row: Any, titles: dict[str, list[Job]],
             fixed: Job | None) -> tuple[Job | None, str | None]:
    """The job this row goes into (None for the bank), or an error code."""
    if row.target == "bank":
        return None, None
    job = fixed
    if job is None:
        found = titles.get(v.get("job", "").strip().lower(), [])
        if not found:
            return None, "unknown_job" if v.get("job") else "required"
        if len(found) > 1:
            return None, "ambiguous_job"
        job = found[0]
    if job.status.startswith("closed"):
        return None, "job_closed"
    return job, None


# --- Starting, mapping, running --------------------------------------------------------------


def _load(s: Session, import_id: UUID, lock: bool = False) -> Any:
    row = s.execute(text(
        "SELECT i.*, f.filename, f.uploaded_at IS NOT NULL AS uploaded"
        " FROM intake.import_jobs i JOIN core.files f ON f.id = i.file_id WHERE i.id = :id"
        + (" FOR UPDATE OF i" if lock else "")), {"id": import_id}).first()
    if row is None:
        raise NotFound
    return row


def _mine(s: Session, current: CurrentSession, import_id: UUID, lock: bool = False) -> Any:
    """The import if the member started it or can see its job or event, else NotFound."""
    row = _load(s, import_id, lock)
    if row.created_by != current.user_id:
        if row.target_job_id:
            workspace.visible_job(s, current, row.target_job_id)
        elif row.target_event_id:
            workspace.event_jobs(s, current, row.target_event_id)
        elif identity.access(current).scope != "tenant":
            raise NotFound
    return row


def _uploader(row: Any) -> CurrentSession:
    return CurrentSession(session_id=row.id, user_id=row.created_by, tenant_id=row.tenant_id)


_JSON = {"headers", "column_mapping", "row_errors"}


def _set(s: Session, import_id: UUID, **cols: Any) -> None:
    """Update columns of one import (names come from this module, never from input)."""
    sets = ", ".join(f"{k} = CAST(:{k} AS jsonb)" if k in _JSON else f"{k} = :{k}"
                     for k in cols)
    s.execute(text(f"UPDATE intake.import_jobs SET {sets}, updated_at = now()"  # noqa: S608
                   " WHERE id = :id"), {**cols, "id": import_id})
    if cols.get("status") in ("done", "failed"):
        r = s.execute(text("SELECT created_by, target_job_id FROM intake.import_jobs"
                           " WHERE id = :id"), {"id": import_id}).one()
        events.emit(s, "intake.import_finished", import_id=import_id, user_id=r.created_by,
                    job_id=r.target_job_id, status=cols["status"])


def start(current: CurrentSession, body: ImportIn) -> ImportStarted:
    """A file row and an import for the sheet the browser is about to upload."""
    tenant_id = _tenant(current, "pipeline.move")
    if body.file.mime_type not in files.IMPORT_TYPES:
        raise Conflict("unsupported_type")
    if body.file.size_bytes > files.MAX_BYTES["import"]:
        raise Conflict("too_large")
    with tenant_session(tenant_id) as s:
        if body.event_id:
            jobs = workspace.event_jobs(s, current, body.event_id)
            if body.job_id and body.job_id not in {j.id for j in jobs}:
                raise NotFound
        if body.job_id and workspace.visible_job(s, current, body.job_id).status.startswith(
                "closed"):
            raise Conflict("job_closed")
        file_id, url = files.create(s, tenant_id, current.user_id, body.file.filename,
                                    body.file.mime_type, body.file.size_bytes,
                                    bytes.fromhex(body.file.sha256), "import")
        import_id = uuid7()
        s.execute(text(
            "INSERT INTO intake.import_jobs (id, tenant_id, kind, file_id, target, target_job_id,"
            " target_event_id, status, created_by)"
            " VALUES (:id, :t, 'excel', :f, :tg, :j, :e, 'uploading', :u)"),
            {"id": import_id, "t": tenant_id, "f": file_id, "tg": body.target, "j": body.job_id,
             "e": body.event_id, "u": current.user_id})
    return ImportStarted(import_id=import_id, upload_url=url)


def uploaded(current: CurrentSession, import_id: UUID) -> ImportJob:
    """The browser finished its PUT: check storage holds the file; the worker reads it next."""
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        row = _mine(s, current, import_id, lock=True)
        if row.status == "uploading":
            f = files.get(s, row.file_id)
            assert f is not None
            try:
                files.confirm(s, f)
            except files.UploadMissing:
                raise Conflict("upload_missing") from None
            _set(s, import_id, status="reading")
    return get(current, import_id)


def _file_rows(s: Session, row: Any) -> tuple[list[str], list[tuple[int, list[str]]]]:
    f = files.get(s, row.file_id)
    assert f is not None
    data = files.read(f)
    if hashlib.sha256(data).digest() != f.sha256 or len(data) != f.size_bytes:
        raise SheetError("upload_mismatch")
    return _sheet(data)


def read(tenant_id: UUID, import_id: UUID) -> None:
    """Worker: the header row, and a mapping (remembered for these headers, else suggested)."""
    with tenant_session(tenant_id) as s:
        row = _load(s, import_id, lock=True)
        if row.status != "reading":
            return
        try:
            headers, _ = _file_rows(s, row)
        except SheetError as e:
            _set(s, import_id, status="failed", error=e.code)
            return
        except Exception:
            _set(s, import_id, status="failed", error="unreadable")
            return
        saved = s.execute(text("SELECT mapping FROM intake.column_mappings"
                               " WHERE header_signature = :h"),
                          {"h": _signature(headers)}).scalar()
        per_row_job = row.target == "event" and row.target_job_id is None
        # A remembered field that no longer exists (renamed since) is dropped.
        mapping = [None if (f == "job" and not per_row_job) or f not in _FIELDS else f
                   for f in saved] \
            if saved and len(saved) == len(headers) else suggest(headers, per_row_job)
        _set(s, import_id, status="mapping", headers=json.dumps(headers),
             column_mapping=json.dumps(mapping))


def set_mapping(current: CurrentSession, import_id: UUID, body: MappingIn) -> ImportJob:
    """Save the recruiter's mapping (remembered for these headers) and check every row."""
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        row = _mine(s, current, import_id, lock=True)
        if row.status not in ("mapping", "ready"):
            raise Conflict("not_mappable")
        if len(body.mapping) != len(row.headers):
            raise Conflict("mapping_mismatch")
        chosen = [f for f in body.mapping if f]
        if len(chosen) != len(set(chosen)):
            raise Conflict("field_twice")
        if not {"full_name", "first_name", "last_name"} & set(chosen):
            raise Conflict("name_column_required")
        needs_job = row.target == "event" and row.target_job_id is None
        if needs_job != ("job" in chosen):
            raise Conflict("job_column_required" if needs_job else "job_column_not_allowed")
        s.execute(text(
            "INSERT INTO intake.column_mappings (tenant_id, header_signature, mapping)"
            " VALUES (:t, :h, CAST(:m AS jsonb)) ON CONFLICT (tenant_id, header_signature)"
            " DO UPDATE SET mapping = excluded.mapping, updated_at = now()"),
            {"t": row.tenant_id, "h": _signature(row.headers), "m": json.dumps(body.mapping)})
        _set(s, import_id, status="validating", column_mapping=json.dumps(body.mapping))
    return get(current, import_id)


def _targets(s: Session, row: Any) -> tuple[dict[str, list[Job]], Job | None]:
    u = _uploader(row)
    if row.target_event_id:
        jobs = workspace.event_jobs(s, u, row.target_event_id)
        fixed = next((j for j in jobs if j.id == row.target_job_id), None)
        return _jobs_by_title(jobs), fixed
    if row.target_job_id:
        return {}, workspace.visible_job(s, u, row.target_job_id)
    return {}, None


def _check(s: Session, row: Any, rows: list[tuple[int, list[str]]]
           ) -> Iterator[tuple[int, list[str], CandidateIn | None, Job | None, list[RowError]]]:
    titles, fixed = _targets(s, row)
    for n, cells in rows:
        v = _row(cells, row.column_mapping)
        candidate, errs = to_candidate(v)
        job, code = _job_for(v, row, titles, fixed)
        if code:
            errs.append(("job", code))
        yield n, cells, candidate, job, [RowError(row=n, field=f, code=c)  # type: ignore[arg-type]
                                         for f, c in errs]


def validate(tenant_id: UUID, import_id: UUID) -> None:
    """Worker: check every row; the preview shows the counts and the first errors."""
    with tenant_session(tenant_id) as s:
        row = _load(s, import_id, lock=True)
        if row.status != "validating":
            return
        try:
            _, rows = _file_rows(s, row)
        except SheetError as e:
            _set(s, import_id, status="failed", error=e.code)
            return
        errors: list[RowError] = []
        valid = 0
        for *_, errs in _check(s, row, rows):
            errors += errs
            valid += not errs
        _set(s, import_id, status="ready", total=len(rows), valid=valid,
             row_errors=json.dumps([e.model_dump() for e in errors[:200]]))


def run(current: CurrentSession, import_id: UUID) -> ImportJob:
    """Import the valid rows (the worker does the work)."""
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        row = _mine(s, current, import_id, lock=True)
        if row.status != "ready" or row.valid == 0:
            raise Conflict("not_ready")
        _set(s, import_id, status="importing", processed=0, added=0, duplicates=0, failed=0)
    return get(current, import_id)


_MESSAGES = {"required": "missing", "invalid": "not valid", "unknown_job": "no such job in the"
             " event", "ambiguous_job": "two jobs in the event have this title",
             "job_closed": "the job is closed", "already_in_job": "already in the job"}
_BLOCKED = "blocked: this person asked to be removed"


def _error_file(row: Any, headers: list[str], failed: list[tuple[list[str], list[str]]]) -> bytes:
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet("Failed rows")
    ws.append([*headers, "Error"])
    for cells, problems in failed:
        ws.append([*cells[:len(headers)], *[""] * (len(headers) - len(cells)),
                   "; ".join(problems)])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def import_rows(tenant_id: UUID, import_id: UUID) -> None:
    """Worker: add the valid rows in chunks of CHUNK, one transaction each. `processed` is
    saved with each chunk, so a restarted task carries on after the last chunk it finished."""
    with tenant_session(tenant_id) as s:
        row = _load(s, import_id)
        if row.status != "importing":
            return
        try:
            _, rows = _file_rows(s, row)
        except SheetError as e:
            _set(s, import_id, status="failed", error=e.code)
            return
    try:
        _import(tenant_id, import_id, row, rows)
    except Exception:
        with tenant_session(tenant_id) as s:  # never leave it stuck on "importing"
            _set(s, import_id, status="failed", error="interrupted")
        raise


def _import(tenant_id: UUID, import_id: UUID, row: Any, rows: list[tuple[int, list[str]]]
            ) -> None:
    u = _uploader(row)
    failed: list[tuple[list[str], list[str]]] = []
    start_at = row.processed
    for i in range(0, len(rows), CHUNK):
        chunk = rows[i:i + CHUNK]
        with tenant_session(tenant_id) as s:
            row = _load(s, import_id, lock=True)
            done_here = {"added": 0, "duplicates": 0, "failed": 0}
            for n, cells, candidate, job, errs in _check(s, row, chunk):
                if errs or candidate is None:
                    failed.append((cells, [f"{e.field}: {_MESSAGES.get(e.code, e.code)}"
                                           for e in errs]))
                    if i >= start_at:
                        done_here["failed"] += 1
                    continue
                if compliance.blocked(s, candidate):  # one blocked row mustn't stop the rest
                    failed.append((cells, [_BLOCKED]))
                    if i >= start_at:
                        done_here["failed"] += 1
                    continue
                if i < start_at:
                    continue  # imported before a restart
                note = _row(cells, row.column_mapping).get("note")
                found = bank.find_duplicates(s, candidate)
                if found:
                    blob, key_id = crypto.encrypt(_ROW_KIND, json.dumps(
                        {**candidate.model_dump(), "note": note}))
                    s.execute(text(
                        "INSERT INTO intake.import_rows (id, tenant_id, import_job_id, row_number,"
                        " data_encrypted, key_id, job_id, candidate_id, reason, status)"
                        " VALUES (:id, :t, :i, :n, :d, :k, :j, :c, :r, 'pending')"),
                        {"id": uuid7(), "t": tenant_id, "i": import_id, "n": n, "d": blob,
                         "k": key_id, "j": job and job.id, "c": found[0].candidate_id,
                         "r": found[0].reason})
                    done_here["duplicates"] += 1
                    continue
                candidate_id = bank.create_candidate(s, u, candidate, "excel")
                identity.audit(s, u, "candidate.created", "candidate", candidate_id,
                               {"origin": "excel", "import": str(import_id)})
                if job:
                    workspace.add_to_pipeline(s, u, job.id, candidate_id, "excel")
                if note:
                    workspace.add_note(s, u, candidate_id, note[:5000])
                done_here["added"] += 1
            if i >= start_at:
                s.execute(text(
                    "UPDATE intake.import_jobs SET processed = :p, added = added + :a,"
                    " duplicates = duplicates + :d, failed = failed + :f, updated_at = now()"
                    " WHERE id = :id"),
                    {"p": i + len(chunk), "a": done_here["added"], "d": done_here["duplicates"],
                     "f": done_here["failed"], "id": import_id})
    with tenant_session(tenant_id) as s:
        row = _load(s, import_id, lock=True)
        error_file = None
        if failed:
            headers = row.headers
            error_file = files.put(s, tenant_id, row.created_by,
                                   re.sub(r"\.\w+$", "", row.filename) + " - failed rows.xlsx",
                                   files.XLSX, _error_file(row, headers, failed), "export")
        _set(s, import_id, status="done", error_file_id=error_file,
             finished_at=datetime.now(UTC))
        identity.audit(s, u, "import.finished", "import", import_id,
                       {"added": str(row.added), "duplicates": str(row.duplicates)})


# --- Reading an import ----------------------------------------------------------------------


def _summary(s: Session, current: CurrentSession, row: Any) -> ImportJob:
    pending = s.execute(text("SELECT count(*) FROM intake.import_rows WHERE import_job_id = :i"
                             " AND status = 'pending'"), {"i": row.id}).scalar_one()
    samples = None
    # shortcut: samples re-read the sheet from storage on each request while mapping; keep
    # them (encrypted) on the import if big sheets make this slow.
    if row.headers and identity.has_permission(current, "contacts.view") \
            and row.status in ("mapping", "ready", "validating"):
        try:
            samples = [cells for _, cells in _file_rows(s, row)[1][:3]]
        except SheetError:
            samples = None
    return ImportJob(
        id=row.id, filename=row.filename, target=row.target, target_job_id=row.target_job_id,
        target_event_id=row.target_event_id,
        status="uploading" if row.status == "uploading" or not row.uploaded else row.status,
        error=row.error, headers=row.headers, mapping=row.column_mapping, samples=samples,
        total=row.total, valid=row.valid, processed=row.processed, added=row.added,
        duplicates=row.duplicates, pending_duplicates=pending, failed=row.failed,
        row_errors=[RowError(**e) for e in row.row_errors or []],
        has_error_file=row.error_file_id is not None, created_at=row.created_at)


def get(current: CurrentSession, import_id: UUID) -> ImportJob:
    with tenant_session(_tenant(current, "candidates.view")) as s:
        return _summary(s, current, _mine(s, current, import_id))


def status(current: CurrentSession, import_id: UUID) -> tuple[str, int]:
    """(status, processed) for the live progress stream, without re-reading the file."""
    with tenant_session(_tenant(current, "candidates.view")) as s:
        row = _mine(s, current, import_id)
        return ("uploading" if not row.uploaded else row.status), row.processed


def recent(current: CurrentSession, job_id: UUID | None, event_id: UUID | None
           ) -> list[ImportJob]:
    """Imports of the last 30 days into this job, this event, or (neither) the bank."""
    with tenant_session(_tenant(current, "candidates.view")) as s:
        if job_id:
            workspace.visible_job(s, current, job_id)
        if event_id:
            workspace.event_jobs(s, current, event_id)
        ids = s.execute(text(
            "SELECT id FROM intake.import_jobs WHERE created_at > now() - interval '30 days'"
            " AND CASE WHEN CAST(:j AS uuid) IS NOT NULL THEN target = 'job' AND target_job_id = :j"
            "  WHEN CAST(:e AS uuid) IS NOT NULL THEN target_event_id = :e"
            "  ELSE target = 'bank' END ORDER BY created_at DESC LIMIT 20"),
            {"j": job_id, "e": event_id}).scalars().all()
        out = []
        for i in ids:
            try:
                out.append(_summary(s, current, _mine(s, current, i)))
            except NotFound:
                continue
        return out


def error_file_url(current: CurrentSession, import_id: UUID) -> str:
    with tenant_session(_tenant(current, "candidates.view")) as s:
        row = _mine(s, current, import_id)
        f = files.get(s, row.error_file_id) if row.error_file_id else None
        if f is None:
            raise NotFound
        return files.download_url(f)


# --- Duplicates: approve (update + add to the job) or skip ------------------------------------


def _values(c: CandidateIn, contacts: bool) -> SheetValues:
    place = taxonomy.get_places([c.location_id]).get(c.location_id) if c.location_id else None
    return SheetValues(full_name=c.full_name, current_title=c.current_title,
                       current_company=c.current_company, location=place,
                       experience_years=c.experience_years,
                       email=c.email if contacts else None, phone=c.phone if contacts else None,
                       links=c.links)


def _sheet_row(r: Any) -> tuple[CandidateIn, str | None]:
    data = json.loads(crypto.decrypt(_ROW_KIND, r.data_encrypted, r.key_id))
    note = data.pop("note", None)
    return CandidateIn(**data), note


def duplicates(current: CurrentSession, import_id: UUID) -> list[ImportDuplicate]:
    """Rows that matched someone already in the workspace, with both sets of details."""
    # shortcut: every row at once; page them when an import holds a few hundred duplicates.
    with tenant_session(_tenant(current, "candidates.view")) as s:
        _mine(s, current, import_id)
        rows = s.execute(text(
            "SELECT r.*, j.title AS job_title FROM intake.import_rows r"
            " LEFT JOIN workspace.jobs j ON j.id = r.job_id WHERE r.import_job_id = :i"
            " ORDER BY r.row_number"), {"i": import_id}).all()
        see = identity.has_permission(current, "contacts.view")
        out = []
        for r in rows:
            sheet, _ = _sheet_row(r)
            reveal = see and workspace.in_any_pipeline(s, r.candidate_id)
            c = bank.get_candidate(s, r.candidate_id, reveal)
            contact = {k.kind: k.value for k in reversed(c.contacts or [])}
            out.append(ImportDuplicate(
                id=r.id, row=r.row_number, status=r.status, reason=r.reason, job_id=r.job_id,
                job_title=r.job_title, candidate_id=r.candidate_id, sheet=_values(sheet, see),
                existing=SheetValues(
                    full_name=c.full_name, current_title=c.current_title,
                    current_company=c.current_company, location=c.location,
                    experience_years=None if c.total_experience_months is None
                    else round(c.total_experience_months / 12, 1),
                    email=contact.get("email"), phone=contact.get("phone"),
                    links=[x.url for x in c.links])))
        return out


def _decide_rows(s: Session, import_id: UUID, body: DecisionIn, status: str) -> list[Any]:
    return list(s.execute(text(
        "SELECT * FROM intake.import_rows WHERE import_job_id = :i AND status = :st"
        " AND (:all OR id = ANY(:ids)) ORDER BY row_number FOR UPDATE"),
        {"i": import_id, "st": status, "all": body.all, "ids": body.ids}).all())


def approve(current: CurrentSession, import_id: UUID, body: DecisionIn) -> int:
    """The sheet's details replace the candidate's (old values kept in its history), and the
    candidate joins the row's job. Returns how many rows were approved."""
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        _mine(s, current, import_id)
        rows = _decide_rows(s, import_id, body, "pending")
        for r in rows:
            sheet, note = _sheet_row(r)
            bank.update_candidate(s, current, r.candidate_id, sheet, "excel", r.id)
            entry_id = None
            if r.job_id:
                try:
                    entry_id = workspace.add_to_pipeline(s, current, r.job_id, r.candidate_id,
                                                         "excel").id
                except Conflict as e:
                    if str(e) != "already_in_job":
                        raise
            if note:  # shortcut: undo keeps this note; take it back too if that confuses people
                workspace.add_note(s, current, r.candidate_id, note[:5000])
            s.execute(text(
                "UPDATE intake.import_rows SET status = 'approved', pipeline_entry_id = :e,"
                " decided_by = :u, decided_at = now() WHERE id = :id"),
                {"e": entry_id, "u": current.user_id, "id": r.id})
            identity.audit(s, current, "candidate.updated", "candidate", r.candidate_id,
                           {"source": "excel", "import": str(import_id)})
        return len(rows)


def skip(current: CurrentSession, import_id: UUID, body: DecisionIn) -> int:
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        _mine(s, current, import_id)
        rows = _decide_rows(s, import_id, body, "pending")
        s.execute(text("UPDATE intake.import_rows SET status = 'skipped', decided_by = :u,"
                       " decided_at = now() WHERE id = ANY(:ids)"),
                  {"u": current.user_id, "ids": [r.id for r in rows]})
        return len(rows)


def undo(current: CurrentSession, import_id: UUID, body: DecisionIn) -> int:
    """Put decided rows back to pending; an approval's changes and job entry are taken back."""
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        _mine(s, current, import_id)
        rows = [*_decide_rows(s, import_id, body, "approved"),
                *_decide_rows(s, import_id, body, "skipped")]
        for r in rows:
            if r.status == "approved":
                bank.revert_changes(s, r.id)
                if r.pipeline_entry_id:
                    workspace.remove_entry(s, r.pipeline_entry_id)
            s.execute(text("UPDATE intake.import_rows SET status = 'pending',"
                           " pipeline_entry_id = NULL, decided_by = NULL, decided_at = NULL"
                           " WHERE id = :id"), {"id": r.id})
        return len(rows)
