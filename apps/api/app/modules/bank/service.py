"""Talent bank: profiles, contacts and the tenant's candidates (PRD §8; DATA_MODEL §3.1, §7).

The module's only entry point. Functions that take a Session run in the caller's tenant
transaction, so intake can add a candidate and its pipeline entry atomically.
"""

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import phonenumbers
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core import crypto
from app.core.tenant import shared_session
from app.modules.bank import pool as _pool
from app.modules.bank.schemas import (
    BankFilter,
    BankGrowth,
    BankPage,
    BankRow,
    Candidate,
    CandidateCard,
    CandidateIn,
    Change,
    Contact,
    Duplicate,
    DuplicateRules,
    EducationRow,
    ExperienceRow,
    ExternalProfile,
    Forgotten,
    History,
    Link,
    LinkKind,
    Origin,
    Pool,
    PoolProfile,
    Reason,
    ResumeFile,
    RuleField,
    SkillRow,
    SourceRecord,
    Stored,
    Tag,
    TagChange,
    TagCount,
    TagPair,
)
from app.modules.identity import service as identity
from app.modules.identity.service import Conflict, CurrentSession, NotFound
from app.modules.taxonomy import service as taxonomy

# --- Normalising dedupe keys (PRD §6.4) ------------------------------------------------------

_HOSTS: dict[str, LinkKind] = {"linkedin.com": "linkedin", "github.com": "github",
                               "stackoverflow.com": "stackoverflow", "orcid.org": "orcid"}


def normalize_email(v: str) -> str:
    return v.strip().lower()


def normalize_phone(v: str, region: str | None = None) -> str:
    """E.164 when the number parses (a local number takes the workspace's country), else
    "+" and digits only. "+91 98450 11223", "098450 11223" and "9845011223" agree in India."""
    plus = v.strip().startswith("+")
    digits = re.sub(r"\D", "", v)
    country = region.upper() if region and len(region) == 2 else None
    # A sheet cell typed as a number loses its "+": "919845011223" is tried as "+91…" too.
    for raw, c in ((v, country), ("+" + digits, None)):
        try:
            n = phonenumbers.parse(raw, c)
        except phonenumbers.NumberParseException:
            continue
        if phonenumbers.is_valid_number(n):
            return phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.E164)
    return ("+" if plus else "") + digits


def normalize_url(v: str) -> tuple[LinkKind, str]:
    """(kind, key): host without www, path without trailing slash; scheme and query dropped."""
    parts = urlsplit(v if "//" in v else "//" + v)
    host = (parts.hostname or "").removeprefix("www.")
    kind: LinkKind = next((k for h, k in _HOSTS.items() if host == h or host.endswith("." + h)),
                          "website")
    return kind, host + parts.path.rstrip("/").lower()


def _contacts(s: Session, body: CandidateIn) -> list[tuple[str, str]]:
    """(kind, normalised value) for the email and phone given."""
    region = identity.tenant_region(s) if body.phone else None
    return [(k, v) for k, v in (("email", body.email and normalize_email(body.email)),
                                ("phone", body.phone and normalize_phone(body.phone, region)))
            if v]


# --- Duplicates ----------------------------------------------------------------------------

# PRD §6.4 defaults: same email, phone or profile link; or a similar name at the same company,
# or in the same place.
DEFAULT_RULES: list[list[RuleField]] = [["email"], ["phone"], ["link"], ["name", "company"],
                                        ["name", "location"]]
_REASONS: list[Reason] = ["email", "phone", "link", "name"]  # strongest first


def duplicate_rules(s: Session) -> list[list[RuleField]]:
    rules = s.execute(text("SELECT rules FROM bank.duplicate_rules")).scalar()
    return rules if rules is not None else DEFAULT_RULES


def set_duplicate_rules(s: Session, current: CurrentSession, body: DuplicateRules) -> None:
    """Replace the workspace's rules. They apply to every later intake, not to past ones."""
    assert current.tenant_id
    s.execute(text(
        "INSERT INTO bank.duplicate_rules (tenant_id, rules, updated_by)"
        " VALUES (:t, CAST(:r AS jsonb), :u) ON CONFLICT (tenant_id) DO UPDATE"
        " SET rules = excluded.rules, updated_by = excluded.updated_by, updated_at = now()"),
        {"t": current.tenant_id, "r": json.dumps(body.rules), "u": current.user_id})
    identity.audit(s, current, "duplicate_rules.updated", "tenant", current.tenant_id)


def find_duplicates(s: Session, body: CandidateIn) -> list[Duplicate]:
    """The tenant's candidates who are this person under the workspace's duplicate rules.
    Strongest match first (email, phone, link, then name)."""
    # shortcut: the name check reads every candidate of the tenant; fine for thousands, switch
    # to an indexed `%` lookup when a tenant's bank passes ~50k (deferred volume work).
    rules = duplicate_rules(s)
    hashes = [crypto.lookup_hash(k, v) for k, v in _contacts(s, body)]
    rows = s.execute(text(
        "SELECT * FROM (SELECT c.id, p.full_name, p.current_title, p.current_company,"
        "  EXISTS (SELECT 1 FROM bank.contact_points cp WHERE cp.profile_id = p.id"
        "   AND cp.kind = 'email' AND cp.value_hmac = ANY(:h)) AS email,"
        "  EXISTS (SELECT 1 FROM bank.contact_points cp WHERE cp.profile_id = p.id"
        "   AND cp.kind = 'phone' AND cp.value_hmac = ANY(:h)) AS phone,"
        "  EXISTS (SELECT 1 FROM bank.profile_links l WHERE l.profile_id = p.id"
        "   AND l.url_normalized = ANY(:u)) AS link,"
        "  similarity(p.full_name, :n) > 0.6 AS name,"
        "  coalesce(lower(p.current_company) = lower(:co), false) AS company,"
        "  coalesce(p.location_place_id = :loc, false) AS location"
        "  FROM bank.candidates c JOIN bank.profiles p ON p.id = c.profile_id) x"
        " WHERE email OR phone OR link OR name"),
        {"h": hashes, "u": [normalize_url(u)[1] for u in body.links], "n": body.full_name,
         "co": body.current_company, "loc": body.location_id}).all()
    found = []
    for r in rows:
        hit = [rule for rule in rules if all(getattr(r, f) for f in rule)]
        if hit:
            reason = next(x for x in _REASONS if any(x in rule for rule in hit))
            found.append(Duplicate(candidate_id=r.id, full_name=r.full_name,
                                   current_title=r.current_title,
                                   current_company=r.current_company, reason=reason))
    return sorted(found, key=lambda d: _REASONS.index(d.reason))[:5]


def keep_separate(s: Session, current: CurrentSession, candidate_id: UUID,
                  others: list[UUID]) -> None:
    """Remember "not the same person", so the pair isn't flagged again."""
    if not others:
        return
    s.execute(text(
        "INSERT INTO bank.duplicate_suspects (id, tenant_id, profile_a_id, profile_b_id, score,"
        " reason, status, decided_by, decided_at)"
        " SELECT CAST(:id AS uuid), :t, me.profile_id, o.profile_id, 1, 'name',"
        " 'kept_separate', :u, now() FROM bank.candidates me, bank.candidates o"
        " WHERE me.id = :me AND o.id = :o"
        " ON CONFLICT DO NOTHING"),
        [{"id": uuid7(), "t": current.tenant_id, "u": current.user_id, "me": candidate_id,
          "o": o} for o in others])


# --- Candidates ----------------------------------------------------------------------------


def create_candidate(s: Session, current: CurrentSession, body: CandidateIn,
                     origin: Origin) -> UUID:
    """A private profile, its contacts and links, and the tenant's candidate row for it."""
    place = taxonomy.get_places([body.location_id]).get(body.location_id) \
        if body.location_id else None
    if body.location_id and place is None:
        raise NotFound
    profile_id, candidate_id = uuid7(), uuid7()
    t = current.tenant_id
    s.execute(text(
        "INSERT INTO bank.profiles (id, tenant_id, full_name, current_title, current_company,"
        " headline, location_place_id, country_code, total_experience_months, provenance)"
        " VALUES (:id, :t, :n, :ti, :co, :hl, :loc, :cc, :exp, CAST(:prov AS jsonb))"),
        {"id": profile_id, "t": t, "n": body.full_name, "ti": body.current_title,
         "co": body.current_company,
         "hl": " at ".join(x for x in (body.current_title, body.current_company) if x) or None,
         "loc": body.location_id, "cc": place.country_code if place else None,
         "exp": None if body.experience_years is None else round(body.experience_years * 12),
         "prov": f'{{"*": "{origin}"}}'})
    for kind, value in _contacts(s, body):
        blob, key_id = crypto.encrypt(kind, value)
        s.execute(text(
            "INSERT INTO bank.contact_points (id, tenant_id, profile_id, kind, value_encrypted,"
            " key_id, value_hmac, is_primary) VALUES (:id, :t, :p, :k, :v, :kid, :h, true)"),
            {"id": uuid7(), "t": t, "p": profile_id, "k": kind, "v": blob, "kid": key_id,
             "h": crypto.lookup_hash(kind, value)})
    for url in dict.fromkeys(body.links):
        kind, key = normalize_url(url)
        s.execute(text(
            "INSERT INTO bank.profile_links (id, tenant_id, profile_id, kind, url, url_normalized)"
            " VALUES (:id, :t, :p, :k, :url, :key)"),
            {"id": uuid7(), "t": t, "p": profile_id, "k": kind,
             "url": url if "//" in url else "https://" + url, "key": key})
    s.execute(text(
        "INSERT INTO bank.candidates (id, tenant_id, profile_id, owner_id, origin, created_by)"
        " VALUES (:id, :t, :p, :u, :o, :u)"),
        {"id": candidate_id, "t": t, "p": profile_id, "u": current.user_id, "o": origin})
    return candidate_id


_PROFILE = {"full_name": "full_name", "current_title": "current_title",
            "current_company": "current_company", "location": "location_place_id",
            "experience": "total_experience_months"}


def _log(s: Session, current: CurrentSession, candidate_id: UUID, field: str, old: str | None,
         new: str | None, source: str, ref: UUID | None) -> None:
    secret = field in ("email", "phone")
    enc = {k: crypto.encrypt(field, v) if secret and v else None
           for k, v in (("old", old), ("new", new))}
    s.execute(text(
        "INSERT INTO bank.candidate_changes (id, tenant_id, candidate_id, field, old_value,"
        " new_value, old_encrypted, new_encrypted, key_id, source, source_ref, changed_by)"
        " VALUES (:id, :t, :c, :f, :o, :n, :oe, :ne, :k, :src, :ref, :u)"),
        {"id": uuid7(), "t": current.tenant_id, "c": candidate_id, "f": field,
         "o": None if secret else old, "n": None if secret else new,
         "oe": enc["old"] and enc["old"][0], "ne": enc["new"] and enc["new"][0],
         "k": next((e[1] for e in enc.values() if e), None), "src": source, "ref": ref,
         "u": current.user_id})


def update_candidate(s: Session, current: CurrentSession, candidate_id: UUID,
                     body: CandidateIn, source: str, ref: UUID | None = None) -> int:
    """Replace the candidate's details with every value given (empty ones change nothing);
    each change is kept with its old value (PRD §6.4). New links are added. Returns the number
    of fields changed."""
    p = s.execute(text(
        "SELECT p.* FROM bank.candidates c JOIN bank.profiles p ON p.id = c.profile_id"
        " WHERE c.id = :c FOR UPDATE OF p"), {"c": candidate_id}).first()
    if p is None:
        raise NotFound
    place = taxonomy.get_places([body.location_id]).get(body.location_id) \
        if body.location_id else None
    new = {"full_name": body.full_name, "current_title": body.current_title,
           "current_company": body.current_company,
           "location": body.location_id if place else None,
           "experience": None if body.experience_years is None
           else round(body.experience_years * 12)}
    changed = 0
    for field, col in _PROFILE.items():
        old, value = getattr(p, col), new[field]
        if value is None or value == old:
            continue
        s.execute(text(f"UPDATE bank.profiles SET {col} = :v, updated_at = now()"  # noqa: S608
                       " WHERE id = :p"), {"v": value, "p": p.id})
        if field == "location" and place:
            s.execute(text("UPDATE bank.profiles SET country_code = :cc WHERE id = :p"),
                      {"cc": place.country_code, "p": p.id})
        _log(s, current, candidate_id, field, None if old is None else str(old), str(value),
             source, ref)
        changed += 1
    s.execute(text("UPDATE bank.profiles SET headline = nullif(concat_ws(' at ',"
                   " current_title, current_company), '') WHERE id = :p"), {"p": p.id})
    for kind, value in _contacts(s, body):
        h = crypto.lookup_hash(kind, value)
        rows = s.execute(text(
            "SELECT id, value_hmac, value_encrypted, key_id FROM bank.contact_points"
            " WHERE profile_id = :p AND kind = :k ORDER BY is_primary DESC, created_at"),
            {"p": p.id, "k": kind}).all()
        if any(r.value_hmac == h for r in rows):
            continue
        blob, key_id = crypto.encrypt(kind, value)
        if rows:  # replace the primary one
            old = crypto.decrypt(kind, rows[0].value_encrypted, rows[0].key_id)
            s.execute(text("UPDATE bank.contact_points SET value_encrypted = :v, key_id = :kid,"
                           " value_hmac = :h WHERE id = :id"),
                      {"v": blob, "kid": key_id, "h": h, "id": rows[0].id})
        else:
            old = None
            s.execute(text(
                "INSERT INTO bank.contact_points (id, tenant_id, profile_id, kind,"
                " value_encrypted, key_id, value_hmac, is_primary)"
                " VALUES (:id, :t, :p, :k, :v, :kid, :h, true)"),
                {"id": uuid7(), "t": current.tenant_id, "p": p.id, "k": kind, "v": blob,
                 "kid": key_id, "h": h})
        _log(s, current, candidate_id, kind, old, value, source, ref)
        changed += 1
    for url in dict.fromkeys(body.links):
        kind, key = normalize_url(url)
        full = url if "//" in url else "https://" + url
        added = s.execute(text(
            "INSERT INTO bank.profile_links (id, tenant_id, profile_id, kind, url, url_normalized)"
            " SELECT :id, :t, :p, :k, :url, :key WHERE NOT EXISTS (SELECT 1 FROM"
            " bank.profile_links WHERE profile_id = :p AND url_normalized = :key) RETURNING id"),
            {"id": uuid7(), "t": current.tenant_id, "p": p.id, "k": kind, "url": full,
             "key": key}).scalar()
        if added:
            _log(s, current, candidate_id, "link", None, full, source, ref)
            changed += 1
    return changed


def revert_changes(s: Session, ref: UUID) -> None:
    """Undo every change one update (source_ref) made, newest first."""
    rows = s.execute(text(
        "SELECT ch.*, c.profile_id FROM bank.candidate_changes ch"
        " JOIN bank.candidates c ON c.id = ch.candidate_id"
        " WHERE ch.source_ref = :r AND ch.reverted_at IS NULL ORDER BY ch.changed_at DESC"),
        {"r": ref}).all()
    for r in rows:
        if r.field in _PROFILE:
            col = _PROFILE[r.field]
            old: Any = r.old_value
            if old is not None and r.field in ("location", "experience"):
                old = int(old)
            s.execute(text(f"UPDATE bank.profiles SET {col} = :v, updated_at = now()"  # noqa: S608
                           " WHERE id = :p"), {"v": old, "p": r.profile_id})
            if r.field == "location":
                place = taxonomy.get_places([old]).get(old) if old else None
                s.execute(text("UPDATE bank.profiles SET country_code = :cc WHERE id = :p"),
                          {"cc": place.country_code if place else None, "p": r.profile_id})
        elif r.field == "link":
            s.execute(text("DELETE FROM bank.profile_links WHERE profile_id = :p AND url = :u"),
                      {"p": r.profile_id, "u": r.new_value})
        else:
            new = crypto.decrypt(r.field, r.new_encrypted, r.key_id)
            h = crypto.lookup_hash(r.field, new)
            if r.old_encrypted is None:
                s.execute(text("DELETE FROM bank.contact_points WHERE profile_id = :p"
                               " AND value_hmac = :h"), {"p": r.profile_id, "h": h})
            else:
                old = crypto.decrypt(r.field, r.old_encrypted, r.key_id)
                blob, key_id = crypto.encrypt(r.field, old)
                s.execute(text(
                    "UPDATE bank.contact_points SET value_encrypted = :v, key_id = :kid,"
                    " value_hmac = :oh WHERE profile_id = :p AND value_hmac = :h"),
                    {"v": blob, "kid": key_id, "oh": crypto.lookup_hash(r.field, old),
                     "p": r.profile_id, "h": h})
        s.execute(text("UPDATE bank.candidate_changes SET reverted_at = now() WHERE id = :id"),
                  {"id": r.id})
    if rows:
        s.execute(text("UPDATE bank.profiles SET headline = nullif(concat_ws(' at ',"
                       " current_title, current_company), '') WHERE id = :p"),
                  {"p": rows[0].profile_id})


def _changes(s: Session, candidate_id: UUID, reveal: bool) -> list[Change]:
    # shortcut: every change at once; page them when a candidate passes a few hundred.
    rows = s.execute(text(
        "SELECT * FROM bank.candidate_changes WHERE candidate_id = :c"
        " ORDER BY changed_at DESC, id DESC"), {"c": candidate_id}).all()
    places = taxonomy.get_places([int(v) for r in rows if r.field == "location"
                                  for v in (r.old_value, r.new_value) if v])
    who = identity.names(s, list({r.changed_by for r in rows}))

    def show(r: Any, plain: str | None, blob: bytes | None) -> str | None:
        if r.field in ("email", "phone"):
            return crypto.decrypt(r.field, blob, r.key_id) if reveal and blob else None
        if r.field == "location" and plain:
            p = places.get(int(plain))
            return p.name if p else None
        return plain

    return [Change(field=r.field, old_value=show(r, r.old_value, r.old_encrypted),
                   new_value=show(r, r.new_value, r.new_encrypted),
                   hidden=r.field in ("email", "phone") and not reveal, source=r.source,
                   changed_by=r.changed_by, changed_by_name=who.get(r.changed_by, ""),
                   changed_at=r.changed_at,
                   reverted=r.reverted_at is not None) for r in rows]


_CARD = ("SELECT c.id, c.owner_id, c.origin, c.created_at, p.id AS profile_id, p.full_name,"
         " p.current_title, p.current_company, p.location_place_id, p.total_experience_months"
         " FROM bank.candidates c JOIN bank.profiles p ON p.id = c.profile_id")


def cards(s: Session, ids: list[UUID]) -> dict[UUID, CandidateCard]:
    rows = s.execute(text(_CARD + " WHERE c.id = ANY(:ids)"), {"ids": ids}).all()
    places = taxonomy.get_places([r.location_place_id for r in rows if r.location_place_id])
    return {r.id: CandidateCard(
        id=r.id, full_name=r.full_name, current_title=r.current_title,
        current_company=r.current_company, location=places.get(r.location_place_id),
        total_experience_months=r.total_experience_months) for r in rows}


def growth(s: Session, since: datetime | None, until: datetime | None) -> BankGrowth:
    """How many candidates the workspace holds, how many joined in the range, how many fresh."""
    r = s.execute(text(
        "SELECT count(*) AS total,"
        " count(*) FILTER (WHERE (CAST(:since AS timestamptz) IS NULL OR c.created_at >= :since)"
        "  AND (CAST(:until AS timestamptz) IS NULL OR c.created_at < :until)) AS added,"
        " count(*) FILTER (WHERE p.last_refreshed_at > now() - interval '180 days') AS fresh"
        " FROM bank.candidates c JOIN bank.profiles p ON p.id = c.profile_id"),
        {"since": since, "until": until}).one()
    return BankGrowth(**r._mapping)


def added_per(s: Session, unit: str, since: datetime | None,
              until: datetime | None) -> tuple[int, list[tuple[datetime, int]]]:
    """Candidates held before the range, and how many joined in each day, week or month of it
    (UTC). unit comes from the caller (day, week or month), never from input."""
    assert unit in ("day", "week", "month")
    before = s.execute(text("SELECT count(*) FROM bank.candidates WHERE created_at < :since"),
                       {"since": since}).scalar() if since else 0
    rows = s.execute(text(
        f"SELECT date_trunc('{unit}', created_at AT TIME ZONE 'UTC') AS start, count(*) AS n"
        " FROM bank.candidates"
        " WHERE (CAST(:since AS timestamptz) IS NULL OR created_at >= :since)"
        "  AND (CAST(:until AS timestamptz) IS NULL OR created_at < :until)"
        " GROUP BY 1 ORDER BY 1"), {"since": since, "until": until}).all()
    return int(before or 0), [(r.start.replace(tzinfo=UTC), r.n) for r in rows]


def owner_of(s: Session, candidate_id: UUID) -> UUID:
    owner: UUID | None = s.execute(text("SELECT owner_id FROM bank.candidates WHERE id = :id"),
                                   {"id": candidate_id}).scalar()
    if owner is None:
        raise NotFound
    return owner


def get_candidate(s: Session, candidate_id: UUID, reveal_contacts: bool) -> Candidate:
    """One candidate; contacts are decrypted only when the caller says the rules allow it."""
    r = s.execute(text(_CARD + " WHERE c.id = :id"), {"id": candidate_id}).first()
    if r is None:
        raise NotFound
    points = s.execute(text(
        "SELECT kind, value_encrypted, key_id FROM bank.contact_points WHERE profile_id = :p"
        " ORDER BY is_primary DESC, created_at"), {"p": r.profile_id}).all()
    links = s.execute(text("SELECT kind, url FROM bank.profile_links WHERE profile_id = :p"
                           " ORDER BY kind, url"), {"p": r.profile_id}).all()
    place = taxonomy.get_places([r.location_place_id]).get(r.location_place_id) \
        if r.location_place_id else None
    return Candidate(
        history=_history(s, r.profile_id), resumes=_resumes(s, candidate_id),
        changes=_changes(s, candidate_id, reveal_contacts),
        id=r.id, full_name=r.full_name, current_title=r.current_title,
        current_company=r.current_company, location=place,
        total_experience_months=r.total_experience_months, owner_id=r.owner_id,
        origin=r.origin, created_at=r.created_at, has_contact=bool(points),
        contacts=[Contact(kind=p.kind, value=crypto.decrypt(p.kind, p.value_encrypted, p.key_id))
                  for p in points] if reveal_contacts else None,
        links=[Link(kind=x.kind, url=x.url) for x in links],
        sources=[SourceRecord(**x._mapping) for x in s.execute(text(
            "SELECT connector_key, url, fetched_at FROM bank.source_records WHERE profile_id = :p"
            " ORDER BY fetched_at DESC"), {"p": r.profile_id})])


# --- Work history and resume files ---------------------------------------------------------


def add_history(s: Session, tenant_id: UUID, candidate_id: UUID, h: History) -> None:
    """Store a new profile's work history (from its resume)."""
    profile_id = s.execute(text("SELECT profile_id FROM bank.candidates WHERE id = :id"),
                           {"id": candidate_id}).scalar_one()
    p = {"t": tenant_id, "p": profile_id}
    for i, e in enumerate(h.experiences):
        s.execute(text(
            "INSERT INTO bank.profile_experiences (id, tenant_id, profile_id, position,"
            " company_name, title, start_date, end_date, is_current)"
            " VALUES (:id, :t, :p, :pos, :co, :ti, :sd, :ed, :cur)"),
            {**p, "id": uuid7(), "pos": i, "co": e.company_name, "ti": e.title,
             "sd": e.start_date, "ed": e.end_date, "cur": e.is_current})
    for ed in h.educations:
        s.execute(text(
            "INSERT INTO bank.profile_educations (id, tenant_id, profile_id, institution, degree,"
            " field, start_year, end_year) VALUES (:id, :t, :p, :i, :d, :f, :sy, :ey)"),
            {**p, "id": uuid7(), "i": ed.institution, "d": ed.degree, "f": ed.field,
             "sy": ed.start_year, "ey": ed.end_year})
    for k in h.skills:
        s.execute(text(
            "INSERT INTO bank.profile_skills (tenant_id, profile_id, skill_id, raw_label,"
            " evidence, source) VALUES (:t, :p, :sk, :raw, :ev, 'resume')"
            " ON CONFLICT DO NOTHING"),
            {**p, "sk": k.skill_id, "raw": k.raw_label, "ev": k.evidence})


def _history(s: Session, profile_id: UUID) -> History:
    p = {"p": profile_id}
    return History(
        experiences=[ExperienceRow(**r._mapping) for r in s.execute(text(
            "SELECT company_name, title, start_date, end_date, is_current"
            " FROM bank.profile_experiences WHERE profile_id = :p ORDER BY position"), p)],
        educations=[EducationRow(**r._mapping) for r in s.execute(text(
            "SELECT institution, degree, field, start_year, end_year FROM bank.profile_educations"
            " WHERE profile_id = :p ORDER BY end_year DESC NULLS FIRST"), p)],
        skills=[SkillRow(**r._mapping) for r in s.execute(text(
            "SELECT ps.skill_id, sk.preferred_label AS label, ps.raw_label, ps.evidence"
            " FROM bank.profile_skills ps JOIN taxonomy.skills sk ON sk.id = ps.skill_id"
            " WHERE ps.profile_id = :p ORDER BY sk.preferred_label"), p)])


def attach_file(s: Session, tenant_id: UUID, candidate_id: UUID, file_id: UUID) -> None:
    """A new resume version for the candidate."""
    s.execute(text(
        "INSERT INTO bank.candidate_files (tenant_id, candidate_id, file_id, kind, version)"
        " SELECT :t, :c, :f, 'resume', coalesce(max(version), 0) + 1 FROM bank.candidate_files"
        " WHERE candidate_id = :c ON CONFLICT DO NOTHING"),
        {"t": tenant_id, "c": candidate_id, "f": file_id})


def _resumes(s: Session, candidate_id: UUID) -> list[ResumeFile]:
    return [ResumeFile(**r._mapping) for r in s.execute(text(
        "SELECT cf.file_id, f.filename, cf.version, f.created_at FROM bank.candidate_files cf"
        " JOIN core.files f ON f.id = cf.file_id WHERE cf.candidate_id = :c AND cf.kind = 'resume'"
        " ORDER BY cf.version DESC"), {"c": candidate_id})]


def has_file(s: Session, candidate_id: UUID, file_id: UUID) -> bool:
    return bool(s.execute(text("SELECT 1 FROM bank.candidate_files WHERE candidate_id = :c"
                               " AND file_id = :f"), {"c": candidate_id, "f": file_id}).first())


# --- Talent bank search (PRD §8.5) ---------------------------------------------------------

def _like(word: str) -> str:
    return "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _where(f: BankFilter, only_owner: UUID | None, only_ids: list[UUID] | None,
           within: list[UUID] | None, added_after: datetime | None
           ) -> tuple[list[str], dict[str, Any]]:
    """SQL conditions (on c = candidates, p = profiles) for the filter and the narrowing."""
    where = ["true"]
    p: dict[str, Any] = {}
    if added_after is not None:
        where.append("c.created_at > :after")
        p["after"] = added_after
    if within is not None:
        where.append("c.id = ANY(:within)")
        p["within"] = within
    if only_owner is not None:
        where.append("(c.owner_id = :me OR c.id = ANY(:mine))")
        p |= {"me": only_owner, "mine": only_ids or []}
    # shortcut: query-time ILIKE + trigram, no index on title/company/skills; switch to the
    # search_tsv column + GIN (DATA_MODEL §7) when a workspace passes ~50k candidates.
    for i, word in enumerate(f.q.split()[:8]):
        p[f"w{i}"] = _like(word)
        where.append(
            f"(p.full_name ILIKE :w{i} OR p.current_title ILIKE :w{i}"
            f" OR p.current_company ILIKE :w{i} OR p.headline ILIKE :w{i}"
            f" OR EXISTS (SELECT 1 FROM bank.profile_skills ps WHERE ps.profile_id = p.id"
            f" AND ps.raw_label ILIKE :w{i}))")
    if f.skill_ids:
        p["skills"], p["n_skills"] = f.skill_ids, len(set(f.skill_ids))
        need = ":n_skills" if f.skills_mode == "all" else "1"
        where.append("(SELECT count(DISTINCT ps.skill_id) FROM bank.profile_skills ps"
                     f" WHERE ps.profile_id = p.id AND ps.skill_id = ANY(:skills)) >= {need}")
    if f.location_ids:
        where.append("p.location_place_id = ANY(:places)")
        p["places"] = f.location_ids
    if f.experience_min is not None:
        where.append("p.total_experience_months >= :exp_min")
        p["exp_min"] = round(f.experience_min * 12)
    if f.experience_max is not None:
        where.append("p.total_experience_months <= :exp_max")
        p["exp_max"] = round(f.experience_max * 12)
    if f.company.strip():
        where.append("p.current_company ILIKE :company")
        p["company"] = _like(f.company.strip())
    if f.origins:
        where.append("c.origin = ANY(:origins)")
        p["origins"] = list(f.origins)
    if f.tag_ids:
        where.append("EXISTS (SELECT 1 FROM bank.candidate_tags ct WHERE ct.candidate_id = c.id"
                     " AND ct.tag_id = ANY(:tags))")
        p["tags"] = f.tag_ids
    if f.owner_id:
        where.append("c.owner_id = :owner")
        p["owner"] = f.owner_id
    if f.added_from:
        where.append("c.created_at >= :from")
        p["from"] = f.added_from
    if f.added_to:
        where.append("c.created_at < CAST(:to AS date) + 1")
        p["to"] = f.added_to
    if f.pool_ids:
        where.append("EXISTS (SELECT 1 FROM bank.talent_pool_members pm"
                     " WHERE pm.candidate_id = c.id AND pm.pool_id = ANY(:pools))")
        p["pools"] = f.pool_ids
    return where, p


def count(s: Session, f: BankFilter, *, added_after: datetime | None = None,
          only_owner: UUID | None = None, only_ids: list[UUID] | None = None) -> int:
    """How many candidates match (saved-search alerts: those added after a moment)."""
    where, p = _where(f, only_owner, only_ids, None, added_after)
    return int(s.execute(text(
        "SELECT count(*) FROM bank.candidates c JOIN bank.profiles p ON p.id = c.profile_id"
        f" WHERE {' AND '.join(where)}"), p).scalar_one())


def search(s: Session, f: BankFilter, *, only_owner: UUID | None = None,
           only_ids: list[UUID] | None = None, within: list[UUID] | None = None,
           limit: int = 50, offset: int = 0) -> BankPage:
    """The workspace's candidates matching every filter, best match first. only_owner/only_ids
    narrow it to what a member without whole-workspace access may see (theirs, or in a job
    they can see). within: only these candidates (a selection)."""
    where, p = _where(f, only_owner, only_ids, within, None)
    p |= {"lim": limit, "off": offset}
    # The one place results are ranked. A semantic score (embeddings, SOURCING_AI_SPEC §9.4)
    # joins this sum when it lands; until then: name and title closeness, newest first.
    rank = ""
    if f.q.strip():
        p["q"] = f.q.strip()
        rank = ("greatest(similarity(p.full_name, :q),"
                " similarity(coalesce(p.current_title, ''), :q)) DESC, ")
    rows = s.execute(text(
        "SELECT c.id, c.origin, c.owner_id, c.created_at AS added_at, p.full_name,"
        " p.current_title, p.current_company, p.location_place_id, p.total_experience_months,"
        " count(*) OVER () AS total"
        " FROM bank.candidates c JOIN bank.profiles p ON p.id = c.profile_id"
        f" WHERE {' AND '.join(where)} ORDER BY {rank}c.created_at DESC, c.id"
        " LIMIT :lim OFFSET :off"), p).all()
    ids = [r.id for r in rows]
    places = taxonomy.get_places([r.location_place_id for r in rows if r.location_place_id])
    owners = identity.names(s, list({r.owner_id for r in rows}))
    tags = tags_of(s, ids)
    return BankPage(total=rows[0].total if rows else 0, rows=[BankRow(
        id=r.id, full_name=r.full_name, current_title=r.current_title,
        current_company=r.current_company, location=places.get(r.location_place_id),
        total_experience_months=r.total_experience_months, origin=r.origin,
        owner_name=owners.get(r.owner_id, ""), added_at=r.added_at,
        tags=tags.get(r.id, [])) for r in rows])


def tags_of(s: Session, candidate_ids: list[UUID]) -> dict[UUID, list[Tag]]:
    rows = s.execute(text(
        "SELECT ct.candidate_id, t.id, t.name FROM bank.candidate_tags ct"
        " JOIN bank.tags t ON t.id = ct.tag_id WHERE ct.candidate_id = ANY(:ids)"
        " ORDER BY t.name"), {"ids": candidate_ids}).all()
    out: dict[UUID, list[Tag]] = {}
    for r in rows:
        out.setdefault(r.candidate_id, []).append(Tag(id=r.id, name=r.name))
    return out


def tags(s: Session) -> list[TagCount]:
    rows = s.execute(text(
        "SELECT t.id, t.name, count(ct.candidate_id) AS n FROM bank.tags t"
        " LEFT JOIN bank.candidate_tags ct ON ct.tag_id = t.id"
        " GROUP BY t.id, t.name ORDER BY t.name")).all()
    return [TagCount(id=r.id, name=r.name, count=r.n) for r in rows]


def change_tags(s: Session, current: CurrentSession, candidate_ids: list[UUID],
                add_names: list[str], remove_ids: list[UUID]) -> TagChange:
    """Add tags by name (created when new) and remove tags by id, on every candidate given.
    Returns exactly what changed, for undo."""
    names = list({" ".join(n.split())[:40]: None for n in add_names if n.strip()})
    for n in names:
        s.execute(text("INSERT INTO bank.tags (id, tenant_id, name, created_by)"
                       " VALUES (:id, :t, :n, :u) ON CONFLICT (tenant_id, name) DO NOTHING"),
                  {"id": uuid7(), "t": current.tenant_id, "n": n, "u": current.user_id})
    add_ids = [r[0] for r in s.execute(text(
        "SELECT id FROM bank.tags WHERE name = ANY(CAST(:n AS citext[]))"), {"n": names})] \
        if names else []
    added = s.execute(text(
        "INSERT INTO bank.candidate_tags (tenant_id, candidate_id, tag_id, added_by)"
        " SELECT :t, c.id, tg.id, :u FROM bank.candidates c, bank.tags tg"
        " WHERE c.id = ANY(:c) AND tg.id = ANY(:tg)"
        " ON CONFLICT DO NOTHING RETURNING candidate_id, tag_id"),
        {"t": current.tenant_id, "u": current.user_id, "c": candidate_ids,
         "tg": add_ids}).all() if add_ids else []
    removed = s.execute(text(
        "DELETE FROM bank.candidate_tags WHERE candidate_id = ANY(:c) AND tag_id = ANY(:tg)"
        " RETURNING candidate_id, tag_id"),
        {"c": candidate_ids, "tg": remove_ids}).all() if remove_ids else []
    return TagChange(added=[TagPair(candidate_id=a, tag_id=b) for a, b in added],
                     removed=[TagPair(candidate_id=a, tag_id=b) for a, b in removed])


def undo_tags(s: Session, current: CurrentSession, change: TagChange) -> None:
    for pr in change.added:
        s.execute(text("DELETE FROM bank.candidate_tags WHERE candidate_id = :c AND tag_id = :g"),
                  {"c": pr.candidate_id, "g": pr.tag_id})
    for pr in change.removed:
        s.execute(text(
            "INSERT INTO bank.candidate_tags (tenant_id, candidate_id, tag_id, added_by)"
            " SELECT :t, c.id, :g, :u FROM bank.candidates c WHERE c.id = :c"
            " AND EXISTS (SELECT 1 FROM bank.tags WHERE id = :g) ON CONFLICT DO NOTHING"),
            {"t": current.tenant_id, "u": current.user_id, "c": pr.candidate_id,
             "g": pr.tag_id})


def primary_contacts(s: Session, candidate_ids: list[UUID]) -> dict[UUID, dict[str, str]]:
    """Decrypted primary email and phone per candidate. Callers decide who may see them."""
    rows = s.execute(text(
        "SELECT DISTINCT ON (c.id, cp.kind) c.id, cp.kind, cp.value_encrypted, cp.key_id"
        " FROM bank.candidates c JOIN bank.contact_points cp ON cp.profile_id = c.profile_id"
        " WHERE c.id = ANY(:ids) ORDER BY c.id, cp.kind, cp.is_primary DESC, cp.created_at"),
        {"ids": candidate_ids}).all()
    out: dict[UUID, dict[str, str]] = {}
    for r in rows:
        out.setdefault(r.id, {})[r.kind] = crypto.decrypt(r.kind, r.value_encrypted, r.key_id)
    return out


def mark_contacted(s: Session, candidate_id: UUID) -> None:
    """An email went out to them (the contact rule, PRD §6.8, reads comms' own log)."""
    s.execute(text("UPDATE bank.candidates SET last_contacted_at = now() WHERE id = :c"),
              {"c": candidate_id})


def visible_ids(s: Session, ids: list[UUID], *, only_owner: UUID | None = None,
                only_ids: list[UUID] | None = None) -> list[UUID]:
    """The given candidates that exist, narrowed like search()."""
    extra = " AND (owner_id = :me OR id = ANY(:mine))" if only_owner is not None else ""
    return list(s.execute(text(
        "SELECT id FROM bank.candidates WHERE id = ANY(:ids)" + extra),
        {"ids": ids, "me": only_owner, "mine": only_ids or []}).scalars())


# --- Talent pools (PRD §8.5): named, workspace-wide lists of candidates -------------------

def pools(s: Session) -> list[Pool]:
    rows = s.execute(text(
        "SELECT tp.id, tp.name, tp.owner_id, tp.created_at, count(pm.candidate_id) AS n"
        " FROM bank.talent_pools tp LEFT JOIN bank.talent_pool_members pm ON pm.pool_id = tp.id"
        " GROUP BY tp.id ORDER BY lower(tp.name)")).all()
    owners = identity.names(s, list({r.owner_id for r in rows}))
    return [Pool(id=r.id, name=r.name, count=r.n, owner_name=owners.get(r.owner_id, ""),
                 created_at=r.created_at) for r in rows]


def _pool_name(name: str) -> str:
    return " ".join(name.split())[:80]


def create_pool(s: Session, current: CurrentSession, name: str) -> UUID:
    pool_id = uuid7()
    made = s.execute(text(
        "INSERT INTO bank.talent_pools (id, tenant_id, name, owner_id) VALUES (:id, :t, :n, :u)"
        " ON CONFLICT (tenant_id, name) DO NOTHING RETURNING id"),
        {"id": pool_id, "t": current.tenant_id, "n": _pool_name(name),
         "u": current.user_id}).first()
    if made is None:
        raise Conflict("name_taken")
    return pool_id


def rename_pool(s: Session, pool_id: UUID, name: str) -> None:
    try:
        with s.begin_nested():
            done = s.execute(text("UPDATE bank.talent_pools SET name = :n WHERE id = :id"
                                  " RETURNING id"), {"n": _pool_name(name), "id": pool_id}).first()
    except IntegrityError as e:
        raise Conflict("name_taken") from e
    if done is None:
        raise NotFound


def delete_pool(s: Session, pool_id: UUID) -> list[UUID]:
    """Returns the members it had, so the pool can be made again (undo)."""
    members = list(s.execute(text("SELECT candidate_id FROM bank.talent_pool_members"
                                  " WHERE pool_id = :id"), {"id": pool_id}).scalars())
    if s.execute(text("DELETE FROM bank.talent_pools WHERE id = :id RETURNING id"),
                 {"id": pool_id}).first() is None:
        raise NotFound
    return members


def add_to_pool(s: Session, current: CurrentSession, pool_id: UUID,
                candidate_ids: list[UUID]) -> list[UUID]:
    """Returns the candidates newly added (for undo)."""
    if s.execute(text("SELECT 1 FROM bank.talent_pools WHERE id = :id"),
                 {"id": pool_id}).first() is None:
        raise NotFound
    return list(s.execute(text(
        "INSERT INTO bank.talent_pool_members (tenant_id, pool_id, candidate_id, added_by)"
        " SELECT :t, :p, c.id, :u FROM bank.candidates c WHERE c.id = ANY(:c)"
        " ON CONFLICT DO NOTHING RETURNING candidate_id"),
        {"t": current.tenant_id, "p": pool_id, "u": current.user_id,
         "c": candidate_ids}).scalars())


def remove_from_pool(s: Session, pool_id: UUID, candidate_ids: list[UUID]) -> list[UUID]:
    return list(s.execute(text(
        "DELETE FROM bank.talent_pool_members WHERE pool_id = :p AND candidate_id = ANY(:c)"
        " RETURNING candidate_id"), {"p": pool_id, "c": candidate_ids}).scalars())


# --- What sourcing reads (bank.pool) --------------------------------------------------------

sourcing_pool = _pool.sourcing_pool
summary_compact = _pool.summary_compact
profile_text = _pool.profile_text


# --- Profiles found on public sources (SOURCING_AI_SPEC §4.2, §6) ---------------------------

def _write_profile(s: Session, tenant_id: UUID | None, x: ExternalProfile) -> UUID:
    """A new profile with its link, skills, current job and source record. tenant_id None:
    the common bank (s must then be a shared_session)."""
    pid = uuid7()
    p = {"t": tenant_id, "p": pid}
    s.execute(text(
        "INSERT INTO bank.profiles (id, tenant_id, full_name, headline, current_title,"
        " current_company, location_place_id, country_code, provenance) VALUES (:p, :t, :n,"
        " :h, :ti, :co, :pl, :cc, CAST(:prov AS jsonb))"),
        {**p, "n": x.full_name[:200], "h": x.headline, "ti": x.current_title,
         "co": x.current_company, "pl": x.place_id, "cc": x.country_code,
         "prov": json.dumps({"source": x.connector_key})})
    for url in [x.url, *x.links]:
        kind, key = normalize_url(url)
        s.execute(text("INSERT INTO bank.profile_links (id, tenant_id, profile_id, kind, url,"
                       " url_normalized) VALUES (:id, :t, :p, :k, :u, :n)"),
                  {**p, "id": uuid7(), "k": kind, "u": url[:500], "n": key})
    for k in x.skills:
        s.execute(text(
            "INSERT INTO bank.profile_skills (tenant_id, profile_id, skill_id, raw_label,"
            " evidence, source) VALUES (:t, :p, :sk, :raw, :ev, 'source_record')"
            " ON CONFLICT DO NOTHING"), {**p, "sk": k.skill_id, "raw": k.label, "ev": k.evidence})
    if x.current_title or x.current_company:
        s.execute(text(
            "INSERT INTO bank.profile_experiences (id, tenant_id, profile_id, position,"
            " company_name, title, is_current) VALUES (:id, :t, :p, 0, :co, :ti, true)"),
            {**p, "id": uuid7(), "co": x.current_company or "", "ti": x.current_title or ""})
    s.execute(text(
        "INSERT INTO bank.source_records (id, tenant_id, profile_id, connector_key,"
        " external_id, url, raw, licence_can_share, retention_until) VALUES (:id, :t, :p, :c,"
        " :e, :u, CAST(:raw AS jsonb), :share, :until)"),
        {**p, "id": uuid7(), "c": x.connector_key, "e": x.external_id, "u": x.url,
         "raw": json.dumps(x.raw, default=str), "share": x.can_share,
         "until": (datetime.now(UTC) + timedelta(days=x.retention_days)).date()})
    return pid


def _known(s: Session, x: ExternalProfile) -> UUID | None:
    """A profile this session can see with the same profile page, or the same source id."""
    key = normalize_url(x.url)[1]
    found = s.execute(text("SELECT profile_id FROM bank.profile_links WHERE url_normalized = :u"
                           " ORDER BY tenant_id NULLS LAST LIMIT 1"), {"u": key}).scalar()
    if found is None:
        found = s.execute(text("SELECT profile_id FROM bank.source_records WHERE"
                               " connector_key = :c AND external_id = :e"
                               " ORDER BY tenant_id NULLS LAST LIMIT 1"),
                          {"c": x.connector_key, "e": x.external_id}).scalar()
    return found


def store_external(s: Session, tenant_id: UUID, owner_id: UUID, found: list[ExternalProfile],
                   shared: bool) -> list[Stored]:
    """Put sourced people into the bank and give each a candidate in this workspace (origin
    'sourcing'). Someone already in the bank (same profile page) is reused, never copied.
    New profiles go to the common bank when the workspace shares with it (and the source's
    licence allows it), else stay private to the workspace."""
    out: list[Stored] = []
    seen: set[str] = set()
    for x in found:
        key = normalize_url(x.url)[1]
        if key in seen:
            continue  # the same person from two queries in one run
        seen.add(key)
        profile_id, new = _known(s, x), False
        if profile_id is None and shared and x.can_share:
            with shared_session() as sh:  # its own transaction: the common bank keeps it
                profile_id = _known(sh, x) or _write_profile(sh, None, x)
            new = True
        elif profile_id is None:
            profile_id, new = _write_profile(s, tenant_id, x), True
        cid = s.execute(text("SELECT id FROM bank.candidates WHERE profile_id = :p"),
                        {"p": profile_id}).scalar()
        if cid is None:
            cid = uuid7()
            s.execute(text(
                "INSERT INTO bank.candidates (id, tenant_id, profile_id, owner_id, origin,"
                " created_by) VALUES (:id, :t, :p, :u, 'sourcing', :u)"),
                {"id": cid, "t": tenant_id, "p": profile_id, "u": owner_id})
        out.append(Stored(candidate_id=cid, connector_key=x.connector_key, new=new))
    return out


def adopt(s: Session, tenant_id: UUID, owner_id: UUID, profile_ids: list[UUID]
          ) -> dict[UUID, UUID]:
    """Give common-bank profiles a candidate in this workspace (origin 'bank'), for the ones a
    sourcing run shows; {profile_id: candidate_id}."""
    out: dict[UUID, UUID] = {}
    for pid in profile_ids:
        cid = s.execute(text("SELECT id FROM bank.candidates WHERE profile_id = :p"),
                        {"p": pid}).scalar()
        if cid is None:
            cid = uuid7()
            s.execute(text(
                "INSERT INTO bank.candidates (id, tenant_id, profile_id, owner_id, origin,"
                " created_by) SELECT :id, :t, p.id, :u, 'bank', :u FROM bank.profiles p"
                " WHERE p.id = :p AND p.tenant_id IS NULL"),
                {"id": cid, "t": tenant_id, "p": pid, "u": owner_id})
        out[pid] = cid
    return out


def pool_of(s: Session, candidate_ids: list[UUID]) -> list[PoolProfile]:
    """Scoring profiles for these candidates (the ones a run just stored)."""
    rows = s.execute(text("SELECT id, profile_id, notice_period_days FROM bank.candidates"
                          " WHERE id = ANY(:ids)"), {"ids": candidate_ids}).all()
    return _pool.profiles(s, {r.profile_id: (r.id, r.notice_period_days) for r in rows})


# --- Privacy requests and clean-up (PRD §9.5, DATA_MODEL §15) -------------------------------

def url_key(url: str) -> tuple[str, bytes]:
    return "url", crypto.lookup_hash("url", normalize_url(url)[1])


def lookup_key(s: Session, kind: str, value: str) -> tuple[str, bytes]:
    """(kind, HMAC) of one email, phone or profile link, normalised like stored ones."""
    if kind == "url":
        return url_key(value)
    v = normalize_email(value) if kind == "email" else \
        normalize_phone(value, identity.tenant_region(s))
    return kind, crypto.lookup_hash(kind, v)


def person_keys(s: Session, body: CandidateIn) -> list[tuple[str, bytes]]:
    """(kind, HMAC) of the email, phone and profile links: what the block list holds."""
    return [(k, crypto.lookup_hash(k, v)) for k, v in _contacts(s, body)] + \
        [url_key(u) for u in body.links]


def link_keys(s: Session, profile_ids: list[UUID]) -> dict[UUID, list[tuple[str, bytes]]]:
    out: dict[UUID, list[tuple[str, bytes]]] = {}
    for r in s.execute(text("SELECT profile_id, url_normalized FROM bank.profile_links"
                            " WHERE profile_id = ANY(:ids)"), {"ids": profile_ids}):
        out.setdefault(r.profile_id, []).append(
            ("url", crypto.lookup_hash("url", r.url_normalized)))
    return out


def forget_candidate(s: Session, candidate_id: UUID) -> Forgotten:
    """Delete the candidate and, when the workspace owns it, the profile with its contacts,
    history, links and source records (all cascade). A common-bank profile stays: only this
    workspace's link to it goes. Callers delete the files and pipeline rows first/after."""
    r = s.execute(text("SELECT c.profile_id, p.tenant_id FROM bank.candidates c"
                       " JOIN bank.profiles p ON p.id = c.profile_id WHERE c.id = :id"),
                  {"id": candidate_id}).first()
    if r is None:
        raise NotFound
    keys = [(x.kind, x.value_hmac) for x in s.execute(text(
        "SELECT kind, value_hmac FROM bank.contact_points WHERE profile_id = :p"),
        {"p": r.profile_id})] + link_keys(s, [r.profile_id]).get(r.profile_id, [])
    file_ids = list(s.execute(text("SELECT file_id FROM bank.candidate_files"
                                   " WHERE candidate_id = :c"), {"c": candidate_id}).scalars())
    s.execute(text("DELETE FROM bank.candidates WHERE id = :id"), {"id": candidate_id})
    if r.tenant_id is not None:  # shortcut: removing a common-bank profile is platform work
        s.execute(text("DELETE FROM bank.profiles WHERE id = :p"), {"p": r.profile_id})
    return Forgotten(keys=keys, file_ids=file_ids)


def expired_sourced(s: Session) -> list[UUID]:
    """Candidates found on public sources whose every source record is past its retention
    date, with a profile the workspace owns and in no talent pool. The caller drops the
    ones in a pipeline."""
    return list(s.execute(text(
        "SELECT c.id FROM bank.candidates c JOIN bank.profiles p ON p.id = c.profile_id"
        " WHERE c.origin = 'sourcing' AND p.tenant_id IS NOT NULL"
        " AND EXISTS (SELECT 1 FROM bank.source_records r WHERE r.profile_id = p.id)"
        " AND NOT EXISTS (SELECT 1 FROM bank.source_records r WHERE r.profile_id = p.id"
        "   AND r.retention_until >= current_date)"
        " AND NOT EXISTS (SELECT 1 FROM bank.talent_pool_members m"
        "   WHERE m.candidate_id = c.id)")).scalars())


def clear_expired_raw(s: Session) -> None:
    """Drop raw source payloads past their retention date; the source, link and date stay as
    the record of where the profile came from. Runs in a tenant or the shared session."""
    s.execute(text("UPDATE bank.source_records SET raw = '{}'"
                   " WHERE retention_until < current_date AND raw <> '{}'"))
