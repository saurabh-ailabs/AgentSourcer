from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, Request, UploadFile
from pydantic import ValidationError

from app.api.deps import Current
from app.core import files
from app.modules.careers import service as careers
from app.modules.careers.schemas import (
    ApplicationView,
    ApplyIn,
    CareersSettings,
    CareersSettingsIn,
    Posting,
    PostingIn,
    PublicJobDetail,
    PublicPage,
    ReferralLink,
)
from app.workers import enrich_applicant

router = APIRouter(tags=["careers"])
# No session and no CSRF check: nobody is signed in, so there's nothing to forge.
public = APIRouter(tags=["careers-public"])


@router.get("/settings/careers")
def careers_settings(current: Current) -> CareersSettings:
    return careers.get_settings(current)


@router.put("/settings/careers")
def save_careers_settings(body: CareersSettingsIn, current: Current) -> CareersSettings:
    return careers.save_settings(current, body)


@router.get("/jobs/{job_id}/posting")
def posting(job_id: UUID, current: Current) -> Posting:
    return careers.get_posting(current, job_id)


@router.put("/jobs/{job_id}/posting")
def save_posting(job_id: UUID, body: PostingIn, current: Current) -> Posting:
    return careers.save_posting(current, job_id, body)


@router.post("/jobs/{job_id}/referral-link")
def referral_link(job_id: UUID, current: Current) -> ReferralLink:
    return careers.referral_link(current, job_id)


@router.get("/candidates/{candidate_id}/applications")
def applications(candidate_id: UUID, current: Current) -> list[ApplicationView]:
    return careers.applications_of(current, candidate_id)


@public.get("/public/careers/{slug}")
def public_page(slug: str) -> PublicPage:
    return careers.public_page(slug)


@public.get("/public/careers/{slug}/jobs/{job_slug}")
def public_job(slug: str, job_slug: str, ref: str | None = None) -> PublicJobDetail:
    return careers.public_job(slug, job_slug, ref)


def _ip(request: Request) -> str:
    # Cloudflare in production; the web app's proxy (x-forwarded-for) locally.
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return (request.headers.get("cf-connecting-ip") or forwarded
            or (request.client.host if request.client else "unknown"))


@public.post("/public/careers/{slug}/jobs/{job_slug}/apply", status_code=202)
def apply(slug: str, job_slug: str, request: Request, resume: UploadFile,
          data: Annotated[str, Form(description="ApplyIn as JSON")]) -> None:
    """The apply form: its fields as JSON in `data`, and the resume file."""
    try:
        body = ApplyIn.model_validate_json(data)
    except ValidationError as e:
        raise HTTPException(422, e.errors(include_url=False, include_context=False)) from None
    content = resume.file.read(files.MAX_BYTES["resume"] + 1)
    done = careers.apply(slug, job_slug, body, (resume.filename or "resume",
                                                resume.content_type or "", content), _ip(request))
    if done and done.new:
        enrich_applicant.delay(str(done.tenant_id), str(done.owner_id), str(done.candidate_id),
                               str(done.file_id))
