"""Careers page and applications (PRD §6.7). The module's only entry point.

A workspace publishes a careers page at /careers/<slug> and marks jobs public. Anyone can
apply without signing in: spam checks (Turnstile when the platform has keys, rate limits, a
honeypot) → the person is reused by email/phone or created → into the job's first stage,
tagged careers or referral → their resume fills in the rest in the background (worker), and
they are scored against the job like everyone in it. Referral links are per member and job.
"""

import base64
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
from redis import Redis
from sqlalchemy import text
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core import crypto, events, files
from app.core.config import settings
from app.core.db import engine
from app.core.tenant import tenant_session
from app.modules.bank.schemas import CandidateIn
from app.modules.careers.schemas import (
    Answer,
    ApplicationRecord,
    ApplicationView,
    ApplyIn,
    CareersSettings,
    CareersSettingsIn,
    Posting,
    PostingIn,
    PublicJob,
    PublicJobDetail,
    PublicPage,
    Question,
    ReferralLink,
    ThemeKey,
)
from app.modules.identity import service as identity
from app.modules.identity.service import Conflict, CurrentSession, Forbidden, NotFound
from app.modules.intake import service as intake
from app.modules.workspace import service as workspace
from app.modules.workspace.schemas import JobBasics

_redis = Redis.from_url(settings.redis_url)
# Per workspace: an address sends at most this many applications an hour, an email this many
# a day. shortcut: the address is the proxy's forwarded one; trust it only behind Cloudflare.
IP_PER_HOUR, EMAIL_PER_DAY = 20, 5
_TURNSTILE = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def _tenant(current: CurrentSession, permission: str) -> UUID:
    if current.tenant_id is None or not identity.has_permission(current, permission):
        raise Forbidden
    return current.tenant_id


def _settings_row(s: Session) -> Any:
    return s.execute(text("SELECT * FROM careers.settings")).first()


def notice(s: Session) -> tuple[str | None, str | None]:
    """The workspace's privacy notice link and AI notice (None: the default), for the
    candidate portal."""
    r = _settings_row(s)
    return (r.privacy_notice_url, r.ai_notice_text) if r else (None, None)


# --- Staff: the page ------------------------------------------------------------------------

def get_settings(current: CurrentSession) -> CareersSettings:
    with tenant_session(_tenant(current, "careers.manage")) as s:
        r = _settings_row(s)
        return CareersSettings(published=bool(r and r.published),
                               privacy_notice_url=r.privacy_notice_url if r else None,
                               ai_notice_text=r.ai_notice_text if r else None,
                               path=f"/careers/{identity.tenant_slug(s)}",
                               turnstile=bool(settings.turnstile_secret_key))


def save_settings(current: CurrentSession, body: CareersSettingsIn) -> CareersSettings:
    tenant_id = _tenant(current, "careers.manage")
    with tenant_session(tenant_id) as s:
        s.execute(text(
            "INSERT INTO careers.settings (tenant_id, published, privacy_notice_url,"
            " ai_notice_text, updated_by) VALUES (:t, :p, :u, :a, :by)"
            " ON CONFLICT (tenant_id) DO UPDATE SET published = :p, privacy_notice_url = :u,"
            " ai_notice_text = :a, updated_by = :by, updated_at = now()"),
            {"t": tenant_id, "p": body.published, "u": body.privacy_notice_url,
             "a": (body.ai_notice_text or "").strip() or None, "by": current.user_id})
        identity.audit(s, current, "careers.settings_changed", "tenant", tenant_id,
                       {"published": str(body.published).lower()})
    return get_settings(current)


# --- Staff: a job's posting and referral link ------------------------------------------------

def _job_slug(title: str, job_id: UUID) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60].strip("-")
    return f"{words or 'job'}-{job_id.hex[-6:]}"


def _posting_row(s: Session, job_id: UUID) -> Any:
    return s.execute(text("SELECT * FROM careers.job_postings WHERE job_id = :j"),
                     {"j": job_id}).first()


def _posting(s: Session, job_id: UUID, status: str) -> Posting:
    r = _posting_row(s, job_id)
    page = _settings_row(s)
    base = f"/careers/{identity.tenant_slug(s)}"
    return Posting(is_public=bool(r and r.is_public),
                   questions=[Question.model_validate(q) for q in (r.apply_questions if r else [])],
                   path=f"{base}/{r.slug}" if r else None,
                   page_published=bool(page and page.published), job_open=status == "open")


def get_posting(current: CurrentSession, job_id: UUID) -> Posting:
    with tenant_session(_tenant(current, "candidates.view")) as s:
        job = workspace.visible_job(s, current, job_id)
        return _posting(s, job_id, job.status)


def save_posting(current: CurrentSession, job_id: UUID, body: PostingIn) -> Posting:
    tenant_id = _tenant(current, "jobs.edit")
    with tenant_session(tenant_id) as s:
        job = workspace.visible_job(s, current, job_id)
        # The slug is made once, so links already shared keep working after a rename.
        s.execute(text(
            "INSERT INTO careers.job_postings (tenant_id, job_id, is_public, slug,"
            " apply_questions, published_at)"
            " VALUES (:t, :j, :p, :slug, CAST(:q AS jsonb), CASE WHEN :p THEN now() END)"
            " ON CONFLICT (job_id) DO UPDATE SET is_public = :p, apply_questions = CAST(:q AS"
            " jsonb), published_at = CASE WHEN :p THEN coalesce(careers.job_postings"
            ".published_at, now()) END, updated_at = now()"),
            {"t": tenant_id, "j": job_id, "p": body.is_public,
             "slug": _job_slug(job.title, job_id),
             "q": json.dumps([q.model_dump() for q in body.questions])})
        identity.audit(s, current, "careers.posting_changed", "job", job_id,
                       {"public": str(body.is_public).lower()})
        return _posting(s, job_id, job.status)


def _token(tenant_id: UUID, job_id: UUID, user_id: UUID) -> str:
    # The same member and job always get the same link, so nothing secret is stored.
    raw = crypto.lookup_hash("referral", f"{tenant_id}:{job_id}:{user_id}")
    return base64.urlsafe_b64encode(raw[:16]).decode().rstrip("=")


def referral_link(current: CurrentSession, job_id: UUID) -> ReferralLink:
    """Any member who sees the job can share it; people who apply through it are referrals."""
    tenant_id = _tenant(current, "candidates.view")
    with tenant_session(tenant_id) as s:
        job = workspace.visible_job(s, current, job_id)
        r = _posting_row(s, job_id)
        if r is None:  # a link needs the job's address; it isn't public until someone says so
            s.execute(text(
                "INSERT INTO careers.job_postings (tenant_id, job_id, slug) VALUES (:t, :j, :s)"
                " ON CONFLICT DO NOTHING"),
                {"t": tenant_id, "j": job_id, "s": _job_slug(job.title, job_id)})
            r = _posting_row(s, job_id)
        token = _token(tenant_id, job_id, current.user_id)
        s.execute(text(
            "INSERT INTO careers.referral_links (id, tenant_id, job_id, created_by, token_hash)"
            " VALUES (:id, :t, :j, :u, :h) ON CONFLICT (job_id, created_by) DO NOTHING"),
            {"id": uuid7(), "t": tenant_id, "j": job_id, "u": current.user_id,
             "h": hashlib.sha256(token.encode()).digest()})
        return ReferralLink(path=f"/careers/{identity.tenant_slug(s)}/{r.slug}?ref={token}")


def applications_of(current: CurrentSession, candidate_id: UUID) -> list[ApplicationView]:
    """The candidate's applications to jobs the member can see (the candidate page)."""
    with tenant_session(_tenant(current, "candidates.view")) as s:
        rows = s.execute(text(
            "SELECT a.id, a.job_id, a.source, a.answers, a.created_at, l.created_by AS referrer,"
            " p.apply_questions FROM careers.applications a"
            " LEFT JOIN careers.referral_links l ON l.id = a.referral_link_id"
            " LEFT JOIN careers.job_postings p ON p.job_id = a.job_id"
            " WHERE a.candidate_id = :c ORDER BY a.created_at DESC"), {"c": candidate_id}).all()
        names = identity.names(s, [r.referrer for r in rows if r.referrer])
        out = []
        for r in rows:
            try:
                job = workspace.visible_job(s, current, r.job_id)
            except NotFound:
                continue
            asked = {q["id"]: q["label"] for q in r.apply_questions or []}
            out.append(ApplicationView(
                id=r.id, job_id=r.job_id, job_title=job.title, source=r.source,
                referrer_name=names.get(r.referrer) if r.referrer else None,
                answers=[Answer(question=a.get("label") or asked.get(a["id"], ""),
                                answer=a["answer"]) for a in r.answers],
                created_at=r.created_at))
        return out


def candidate_records(s: Session, candidate_id: UUID) -> list[ApplicationRecord]:
    """Everything stored from the person's applications (export, PRD §9.5)."""
    rows = s.execute(text(
        "SELECT job_id, source, answers, consent_version, consented_at, created_at"
        " FROM careers.applications WHERE candidate_id = :c ORDER BY created_at"),
        {"c": candidate_id}).all()
    return [ApplicationRecord(**{**r._mapping, "answers": [
        Answer(question=a.get("label", ""), answer=a["answer"]) for a in r.answers]})
        for r in rows]


def forget_candidate(s: Session, candidate_id: UUID) -> None:
    """Permanent delete (PRD §9.5): their applications and answers."""
    s.execute(text("DELETE FROM careers.applications WHERE candidate_id = :c"),
              {"c": candidate_id})


# --- Public: the page and the apply form ----------------------------------------------------

@dataclass(frozen=True)
class _Page:
    tenant_id: UUID
    name: str
    theme_key: ThemeKey | None


def _page(slug: str) -> _Page:
    """The published page at this address, else NotFound (also for a paused workspace)."""
    with Session(engine) as s:
        r = s.execute(text("SELECT * FROM careers.page_for(:s)"), {"s": slug.lower()}).first()
    if r is None:
        raise NotFound
    return _Page(r.tenant_id, r.name, r.theme_key)


def _public_jobs(s: Session, job_slug: str | None = None) -> list[tuple[Any, JobBasics]]:
    rows = s.execute(text(
        "SELECT * FROM careers.job_postings WHERE is_public"
        " AND (CAST(:slug AS text) IS NULL OR slug = :slug)"), {"slug": job_slug}).all()
    jobs = {j.id: j for j in workspace.job_basics(s, [r.job_id for r in rows])}
    found = [(r, jobs[r.job_id]) for r in rows if r.job_id in jobs]
    return sorted([x for x in found if x[1].status == "open"],
                  key=lambda x: x[0].published_at or x[1].updated_at, reverse=True)


def _public(r: Any, j: JobBasics) -> dict[str, Any]:
    return {"slug": r.slug, "title": j.title, "locations": j.locations,
            "work_mode": j.work_mode, "exp_min": j.exp_min, "exp_max": j.exp_max,
            "published_at": r.published_at}


def public_page(slug: str) -> PublicPage:
    page = _page(slug)
    with tenant_session(page.tenant_id) as s:
        jobs = [PublicJob(**_public(r, j)) for r, j in _public_jobs(s)]
    return PublicPage(name=page.name, theme_key=page.theme_key, jobs=jobs)


def _referral(s: Session, job_id: UUID, ref: str | None) -> UUID | None:
    if not ref:
        return None
    found: UUID | None = s.execute(text(
        "SELECT id FROM careers.referral_links WHERE token_hash = :h AND job_id = :j"
        " AND disabled_at IS NULL"),
        {"h": hashlib.sha256(ref.encode()).digest(), "j": job_id}).scalar()
    return found


def public_job(slug: str, job_slug: str, ref: str | None = None) -> PublicJobDetail:
    page = _page(slug)
    with tenant_session(page.tenant_id) as s:
        found = _public_jobs(s, job_slug)
        if not found:
            raise NotFound
        r, j = found[0]
        notice = _settings_row(s)
        return PublicJobDetail(
            **_public(r, j), company=page.name, theme_key=page.theme_key,
            description=j.description,
            questions=[Question.model_validate(q) for q in r.apply_questions],
            privacy_notice_url=notice.privacy_notice_url, ai_notice_text=notice.ai_notice_text,
            turnstile_site_key=settings.turnstile_site_key if settings.turnstile_secret_key
            else None, referred=_referral(s, j.id, ref) is not None)


def _over(key: str, limit: int, seconds: int) -> bool:
    pipe = _redis.pipeline()
    pipe.incr(key)
    pipe.expire(key, seconds, nx=True)
    return int(pipe.execute()[0]) > limit


def _human(token: str | None, ip: str) -> bool:
    if not settings.turnstile_secret_key:
        return True
    if not token:
        return False
    try:
        r = httpx.post(_TURNSTILE, timeout=5, data={
            "secret": settings.turnstile_secret_key, "response": token, "remoteip": ip})
        return bool(r.json().get("success"))
    except (httpx.HTTPError, ValueError):
        return False  # can't check: ask them to try again rather than let bots through


@dataclass(frozen=True)
class Applied:
    """What the router hands the worker: a new applicant whose resume fills in the rest."""
    tenant_id: UUID
    owner_id: UUID
    candidate_id: UUID
    file_id: UUID
    new: bool


def apply(slug: str, job_slug: str, body: ApplyIn, resume: tuple[str, str, bytes],
          ip: str) -> Applied | None:
    """One application. None when nothing needs the worker (a bot, or a blocked person:
    both see the usual thank-you, so neither learns anything)."""
    page = _page(slug)
    if body.website:
        return None
    if not body.consent:
        raise Conflict("consent_required")
    t = page.tenant_id
    ip_key = hashlib.sha256(ip.encode()).hexdigest()[:32]
    mail_key = hashlib.sha256(body.email.lower().encode()).hexdigest()[:32]
    if _over(f"t:{t}:apply:ip:{ip_key}", IP_PER_HOUR, 3600) \
            or _over(f"t:{t}:apply:email:{mail_key}", EMAIL_PER_DAY, 86400):
        raise Conflict("too_many")
    if not _human(body.turnstile_token, ip):
        raise Conflict("bot_check")
    filename, mime, data = resume
    if mime not in files.RESUME_TYPES:
        raise Conflict("unsupported_type")
    if not data or len(data) > files.MAX_BYTES["resume"]:
        raise Conflict("too_large")

    with tenant_session(t) as s:
        found = _public_jobs(s, job_slug)
        if not found:
            raise NotFound
        posting, job = found[0]
        answers = []
        for q in (Question.model_validate(x) for x in posting.apply_questions):
            a = (body.answers.get(q.id) or "").strip()[:2000]
            if q.required and not a:
                raise Conflict("answer_required")
            if a:  # the label is kept: questions can change after someone answered
                answers.append({"id": q.id, "label": q.label, "answer": a})
        link = _referral(s, job.id, body.ref)
        notice = _settings_row(s)
        person = CandidateIn(full_name=body.full_name.strip(), email=body.email,
                             phone=(body.phone or "").strip() or None)
        file_id = files.put(s, t, None, filename[:200] or "resume", mime, data, "resume")
        app_id = uuid7()
        actor = CurrentSession(session_id=app_id, user_id=job.owner_id, tenant_id=t)
        got = intake.add_applicant(s, actor, job.id, person, file_id,
                                   "referral" if link else "careers")
        if got is None:  # on the block list: keep nothing
            files.delete(s, [file_id])
            return None
        candidate_id, entry_id, new = got
        version = hashlib.sha256(f"{notice.privacy_notice_url}\n{notice.ai_notice_text or ''}"
                                 .encode()).hexdigest()[:12]
        s.execute(text(
            "INSERT INTO careers.applications (id, tenant_id, job_id, candidate_id,"
            " pipeline_entry_id, source, referral_link_id, answers, resume_file_id,"
            " consent_version, consented_at) VALUES (:id, :t, :j, :c, :e, :src, :l,"
            " CAST(:a AS jsonb), :f, :v, :at)"),
            {"id": app_id, "t": t, "j": job.id, "c": candidate_id, "e": entry_id,
             "src": "referral" if link else "careers", "l": link,
             "a": json.dumps(answers), "f": file_id, "v": version,
             "at": datetime.now(UTC)})
        identity.audit(s, actor, "application.received", "job", job.id,
                       {"source": "referral" if link else "careers"}, system=True)
        events.emit(s, "application.received", job_id=job.id, candidate_id=candidate_id)
    return Applied(t, job.owner_id, candidate_id, file_id, new)


def enrich(applied: Applied) -> None:
    """Worker: fill a new applicant's details from their resume, acting as the job owner."""
    if applied.new:
        intake.enrich_applicant(
            CurrentSession(session_id=uuid7(), user_id=applied.owner_id,
                           tenant_id=applied.tenant_id), applied.candidate_id, applied.file_id)
