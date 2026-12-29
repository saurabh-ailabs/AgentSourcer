"""Talent bank: profiles, contacts and the tenant's candidates (PRD §8; DATA_MODEL §3.1, §7).

The module's only entry point. Functions that take a Session run in the caller's tenant
transaction, so intake can add a candidate and its pipeline entry atomically.
"""

import re
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core import crypto
from app.modules.bank.schemas import (
    Candidate,
    CandidateCard,
    CandidateIn,
    Contact,
    Duplicate,
    EducationRow,
    ExperienceRow,
    History,
    Link,
    LinkKind,
    Origin,
    ResumeFile,
    SkillRow,
)
from app.modules.identity.service import CurrentSession, NotFound
from app.modules.taxonomy import service as taxonomy

# --- Normalising dedupe keys (PRD §6.4) ------------------------------------------------------

_HOSTS: dict[str, LinkKind] = {"linkedin.com": "linkedin", "github.com": "github",
                               "stackoverflow.com": "stackoverflow", "orcid.org": "orcid"}


def normalize_email(v: str) -> str:
    return v.strip().lower()


def normalize_phone(v: str) -> str:
    # shortcut: keeps "+" and digits only, so "+91 98…" and "098…" differ; add a phone library
    # (country from the tenant's region) when Excel imports bring numbers in many formats.
    plus = v.strip().startswith("+")
    return ("+" if plus else "") + re.sub(r"\D", "", v)


def normalize_url(v: str) -> tuple[LinkKind, str]:
    """(kind, key): host without www, path without trailing slash; scheme and query dropped."""
    parts = urlsplit(v if "//" in v else "//" + v)
    host = (parts.hostname or "").removeprefix("www.")
    kind: LinkKind = next((k for h, k in _HOSTS.items() if host == h or host.endswith("." + h)),
                          "website")
    return kind, host + parts.path.rstrip("/").lower()


def _keys(body: CandidateIn) -> dict[str, Any]:
    return {
        "hashes": [crypto.lookup_hash(k, n) for k, n in (
            ("email", body.email and normalize_email(body.email)),
            ("phone", body.phone and normalize_phone(body.phone))) if n],
        "urls": [normalize_url(u)[1] for u in body.links],
    }


# --- Duplicates ----------------------------------------------------------------------------


def find_duplicates(s: Session, body: CandidateIn) -> list[Duplicate]:
    """The tenant's candidates who may be this person: same email, phone or profile link first,
    then a similar name at the same company or place. Exact matches come first."""
    # shortcut: the name check reads every candidate of the tenant; fine for thousands, switch
    # to an indexed `%` lookup when a tenant's bank passes ~50k (deferred volume work).
    k = _keys(body)
    rows = s.execute(text(
        "SELECT DISTINCT ON (c.id) c.id, p.full_name, p.current_title, p.current_company, m.reason"
        " FROM bank.candidates c JOIN bank.profiles p ON p.id = c.profile_id JOIN LATERAL ("
        "  SELECT CASE cp.kind WHEN 'email' THEN 1 ELSE 2 END AS rank, cp.kind AS reason"
        "   FROM bank.contact_points cp WHERE cp.profile_id = p.id AND cp.value_hmac = ANY(:h)"
        "  UNION ALL SELECT 3, 'link' FROM bank.profile_links l"
        "   WHERE l.profile_id = p.id AND l.url_normalized = ANY(:u)"
        "  UNION ALL SELECT 4, 'name' WHERE similarity(p.full_name, :n) > 0.6 AND ("
        "   lower(p.current_company) = lower(:co) OR p.location_place_id = :loc)"
        " ) m ON true ORDER BY c.id, m.rank LIMIT 5"),
        {"h": k["hashes"], "u": k["urls"], "n": body.full_name, "co": body.current_company,
         "loc": body.location_id}).all()
    order = {"email": 0, "phone": 1, "link": 2, "name": 3}
    return sorted((Duplicate(candidate_id=r.id, full_name=r.full_name,
                             current_title=r.current_title, current_company=r.current_company,
                             reason=r.reason) for r in rows), key=lambda d: order[d.reason])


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
    contacts = [(k, v) for k, v in (("email", body.email and normalize_email(body.email)),
                                     ("phone", body.phone and normalize_phone(body.phone))) if v]
    for kind, value in contacts:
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
        id=r.id, full_name=r.full_name, current_title=r.current_title,
        current_company=r.current_company, location=place,
        total_experience_months=r.total_experience_months, owner_id=r.owner_id,
        origin=r.origin, created_at=r.created_at, has_contact=bool(points),
        contacts=[Contact(kind=p.kind, value=crypto.decrypt(p.kind, p.value_encrypted, p.key_id))
                  for p in points] if reveal_contacts else None,
        links=[Link(kind=x.kind, url=x.url) for x in links])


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
