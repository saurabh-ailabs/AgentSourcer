from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse
from pydantic import ValidationError

from app.api.deps import Current
from app.core import files
from app.core.config import settings
from app.modules.comms import service as comms
from app.modules.comms.schemas import (
    Availability,
    AvailabilityIn,
    ConnectUrl,
    ContactRule,
    EmailContext,
    EmailDraft,
    EmailDraftIn,
    EmailIn,
    EmailTemplate,
    EmailTemplateIn,
    EnrollIn,
    Enrollment,
    Interview,
    InterviewContext,
    InterviewIn,
    InterviewOutcome,
    MailboxStatus,
    Message,
    PortalContext,
    PortalDetailsIn,
    PortalInvite,
    PortalInviteIn,
    PortalSlotPick,
    PortalView,
    Provider,
    Sequence,
    SequenceIn,
)
from app.modules.identity.service import Conflict, Forbidden

router = APIRouter(tags=["comms"])
# The candidate portal: no session (the link is the key), so no CSRF check either.
public = APIRouter(tags=["portal-public"])


@router.get("/me/mailbox")
def mailbox(current: Current) -> MailboxStatus:
    """The member's connected mailbox, and which providers can be connected here."""
    return comms.mailbox(current)


@router.post("/me/mailbox/connect/{provider}")
def connect(provider: Provider, current: Current) -> ConnectUrl:
    """Where to send the browser to allow access. 409 provider_unavailable without keys."""
    return comms.connect_url(current, provider)


@router.post("/me/mailbox/test")
def connect_test(current: Current) -> MailboxStatus:
    """Local development only: a mailbox that delivers to Mailpit."""
    return comms.connect_test(current)


@router.delete("/me/mailbox")
def disconnect(current: Current) -> MailboxStatus:
    return comms.disconnect(current)


@router.get("/mailbox/callback/{provider}", include_in_schema=False)
def callback(provider: Provider, current: Current, code: str = "", state: str = "",
             error: str = "") -> RedirectResponse:
    """The provider sends the browser back here; we return it to the profile page."""
    result = "connected"
    try:
        if error or not code:
            raise Conflict("denied")
        comms.finish_connect(current, provider, code, state)
    except (Conflict, Forbidden):
        result = "failed"
    return RedirectResponse(f"{settings.web_url}/settings/profile?mailbox={result}", 303)


@router.get("/email-templates")
def templates(current: Current) -> list[EmailTemplate]:
    return comms.templates(current)


@router.post("/email-templates", status_code=201)
def create_template(body: EmailTemplateIn, current: Current) -> EmailTemplate:
    return comms.create_template(current, body)


@router.put("/email-templates/{template_id}")
def update_template(template_id: UUID, body: EmailTemplateIn, current: Current) -> EmailTemplate:
    """409 in_use: a sequence uses it, so it can't become private."""
    return comms.update_template(current, template_id, body)


@router.delete("/email-templates/{template_id}", status_code=204)
def delete_template(template_id: UUID, current: Current) -> None:
    """409 in_use while a sequence uses it."""
    comms.delete_template(current, template_id)


@router.get("/sequences")
def sequences(current: Current) -> list[Sequence]:
    return comms.sequences(current)


@router.post("/sequences", status_code=201)
def create_sequence(body: SequenceIn, current: Current) -> Sequence:
    """409 template_not_shared: steps use shared templates only."""
    return comms.create_sequence(current, body)


@router.put("/sequences/{sequence_id}")
def update_sequence(sequence_id: UUID, body: SequenceIn, current: Current) -> Sequence:
    return comms.update_sequence(current, sequence_id, body)


@router.delete("/sequences/{sequence_id}", status_code=204)
def delete_sequence(sequence_id: UUID, current: Current) -> None:
    """409 in_use once anyone was in it: turn it off instead."""
    comms.delete_sequence(current, sequence_id)


@router.get("/candidates/{candidate_id}/emails")
def email_context(candidate_id: UUID, current: Current) -> EmailContext:
    return comms.email_context(current, candidate_id)


@router.post("/candidates/{candidate_id}/emails/draft")
def draft(candidate_id: UUID, body: EmailDraftIn, current: Current) -> EmailDraft:
    """A template filled in for this candidate."""
    return comms.draft(current, candidate_id, body)


@router.post("/candidates/{candidate_id}/emails", status_code=201)
def send(candidate_id: UUID, body: EmailIn, current: Current) -> Message:
    """Sends now. 409 with why it can't: no_mailbox, mailbox_expired, no_email, suppressed,
    recently_contacted, not_in_pipeline or send_failed."""
    return comms.send(current, candidate_id, body)


@router.post("/candidates/{candidate_id}/sequences", status_code=201)
def enroll(candidate_id: UUID, body: EnrollIn, current: Current) -> Enrollment:
    """409 as for sending, or already_enrolled, sequence_inactive, needs_job."""
    return comms.enroll(current, candidate_id, body)


@router.post("/sequence-enrollments/{enrollment_id}/stop")
def stop(enrollment_id: UUID, current: Current) -> Enrollment:
    return comms.stop(current, enrollment_id)


@router.get("/settings/contact-rule")
def contact_rule(current: Current) -> ContactRule:
    return comms.contact_rule(current)


@router.put("/settings/contact-rule")
def set_contact_rule(body: ContactRule, current: Current) -> ContactRule:
    """Workspace admins (users.manage)."""
    return comms.set_contact_rule(current, body)



@router.get("/candidates/{candidate_id}/interviews")
def interview_context(candidate_id: UUID, current: Current) -> InterviewContext:
    return comms.interview_context(current, candidate_id)


@router.post("/candidates/{candidate_id}/interviews", status_code=201)
def schedule(candidate_id: UUID, body: InterviewIn, current: Current) -> Interview:
    """Books it on the member's calendar, which sends the invitations. 409 with why it can't:
    no_mailbox, mailbox_expired, no_calendar, meeting_unavailable, unknown_interviewer,
    no_email or calendar_failed."""
    return comms.schedule(current, candidate_id, body)


@router.post("/candidates/{candidate_id}/interviews/availability")
def availability(candidate_id: UUID, body: AvailabilityIn, current: Current) -> Availability:
    return comms.availability(current, candidate_id, body)


@router.put("/interviews/{interview_id}")
def reschedule(interview_id: UUID, body: InterviewIn, current: Current) -> Interview:
    """The organiser only; the job and kind of meeting don't change."""
    return comms.reschedule(current, interview_id, body)


@router.post("/interviews/{interview_id}/cancel")
def cancel_interview(interview_id: UUID, current: Current) -> Interview:
    return comms.cancel_interview(current, interview_id)


@router.post("/interviews/{interview_id}/outcome")
def interview_outcome(interview_id: UUID, body: InterviewOutcome, current: Current) -> Interview:
    return comms.interview_outcome(current, interview_id, body)


@router.get("/candidates/{candidate_id}/portal")
def portal_context(candidate_id: UUID, current: Current) -> PortalContext:
    return comms.portal_context(current, candidate_id)


@router.post("/candidates/{candidate_id}/portal", status_code=201)
def send_portal_invite(candidate_id: UUID, body: PortalInviteIn, current: Current) -> PortalInvite:
    """Emails the link from the member's mailbox; it replaces any earlier link for that job.
    409 as for an email, or no_calendar, meeting_unavailable, unknown_interviewer,
    slot_in_past."""
    return comms.send_portal_invite(current, candidate_id, body)


@router.post("/portal-invites/{invite_id}/revoke")
def revoke_portal_invite(invite_id: UUID, current: Current) -> PortalInvite:
    return comms.revoke_portal_invite(current, invite_id)


def _ip(request: Request) -> str:
    # shortcut: trusts forwarded headers (fine behind Cloudflare/Render);
    # check the proxy if hosting changes.
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return (request.headers.get("cf-connecting-ip") or forwarded
            or (request.client.host if request.client else "unknown"))


@public.get("/public/portal/{token}")
def portal_view(token: str) -> PortalView:
    """404 for an unknown link; an expired or withdrawn one comes back with that state."""
    return comms.portal_view(token)


@public.post("/public/portal/{token}/details")
def portal_details(token: str, request: Request,
                   data: Annotated[str, Form(description="PortalDetailsIn as JSON")],
                   resume: UploadFile | None = None) -> PortalView:
    try:
        body = PortalDetailsIn.model_validate_json(data)
    except ValidationError as e:
        raise HTTPException(422, e.errors(include_url=False, include_context=False)) from None
    file = None
    if resume is not None and resume.filename:
        file = (resume.filename, resume.content_type or "",
                resume.file.read(files.MAX_BYTES["resume"] + 1))
    return comms.portal_details(token, body, file, _ip(request))


@public.post("/public/portal/{token}/assessment")
def portal_assessment_done(token: str, request: Request) -> PortalView:
    return comms.portal_assessment_done(token, _ip(request))


@public.post("/public/portal/{token}/slot")
def portal_pick(token: str, body: PortalSlotPick, request: Request) -> PortalView:
    return comms.portal_pick(token, body.slot_id, _ip(request))
