"""Celery app (ARCHITECTURE §3). Start: celery -A app.workers worker -l info
(on Windows add --pool=solo); nightly jobs also need: celery -A app.workers beat.
Tasks get the tenant from their payload, never from a request."""

from uuid import UUID

from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery = Celery("app", broker=settings.redis_url)
celery.conf.update(task_acks_late=True, worker_prefetch_multiplier=1,
                   task_serializer="json", accept_content=["json"],
                   beat_schedule={
                       "retention-purge": {"task": "compliance.purge",
                                           "schedule": crontab(hour=3, minute=0)},
                       "events": {"task": "events.dispatch", "schedule": 10.0},
                       "sla": {"task": "notifications.sla", "schedule": crontab(minute=5)},
                       # shortcut: one hour (UTC) for everyone; use each person's timezone
                       # when people in many timezones share a workspace.
                       "digest": {"task": "notifications.digest",
                                  "schedule": crontab(hour=3, minute=30)},
                       "sequences": {"task": "comms.send_due", "schedule": 60.0},
                       "replies": {"task": "comms.replies", "schedule": 300.0},
                   })


@celery.task(name="intake.parse_resume", autoretry_for=(ConnectionError,), max_retries=3,
             retry_backoff=True)
def parse_resume(tenant_id: str, parse_id: str) -> None:
    from app.modules.intake import service as intake

    intake.process_resume(UUID(tenant_id), UUID(parse_id))


@celery.task(name="careers.enrich_applicant", autoretry_for=(ConnectionError,), max_retries=3,
             retry_backoff=True)
def enrich_applicant(tenant_id: str, owner_id: str, candidate_id: str, file_id: str) -> None:
    from app.modules.careers import service as careers

    careers.enrich(careers.Applied(UUID(tenant_id), UUID(owner_id), UUID(candidate_id),
                                   UUID(file_id), new=True))


@celery.task(name="intake.read_import", autoretry_for=(ConnectionError,), max_retries=3,
             retry_backoff=True)
def read_import(tenant_id: str, import_id: str) -> None:
    from app.modules.intake import service as intake

    intake.read_import(UUID(tenant_id), UUID(import_id))


@celery.task(name="intake.validate_import", autoretry_for=(ConnectionError,), max_retries=3,
             retry_backoff=True)
def validate_import(tenant_id: str, import_id: str) -> None:
    from app.modules.intake import service as intake

    intake.validate_import(UUID(tenant_id), UUID(import_id))


@celery.task(name="intake.import_rows", autoretry_for=(ConnectionError,), max_retries=3,
             retry_backoff=True)
def import_rows(tenant_id: str, import_id: str) -> None:
    from app.modules.intake import service as intake

    intake.import_rows(UUID(tenant_id), UUID(import_id))


@celery.task(name="sourcing.run", autoretry_for=(ConnectionError,), max_retries=3,
             retry_backoff=True)
def sourcing_run(tenant_id: str, run_id: str) -> None:
    from app.modules.sourcing import service as sourcing

    sourcing.execute(UUID(tenant_id), UUID(run_id))


@celery.task(name="sourcing.explain", autoretry_for=(ConnectionError,), max_retries=3,
             retry_backoff=True)
def explain_candidates(tenant_id: str, job_id: str) -> None:
    from app.modules.sourcing import service as sourcing

    sourcing.run_explanations(UUID(tenant_id), UUID(job_id))


@celery.task(name="compliance.purge")
def retention_purge() -> None:
    """Nightly: sourced people past their source's retention (PRD §9.5)."""
    from app.modules.compliance import service as compliance

    compliance.purge_all()


@celery.task(name="events.dispatch")
def dispatch_events() -> int:
    """Every 10 seconds: hand waiting domain events to the modules that react to them
    (notifications for now), then send the emails they made."""
    from app.core import events
    from app.modules.notifications import service as notifications

    done, tenants = 0, set()
    while batch := events.claim(100):
        for ev in batch:
            try:
                notifications.handle(ev)
            except Exception:  # noqa: BLE001 - one bad event must not stop the rest
                events.release(ev.id)
                continue
            done += 1
            tenants.add(ev.tenant_id)
    for t in tenants:
        notifications.send_emails(t, digest=False)
    return done


@celery.task(name="notifications.sla")
def sla_sweep() -> None:
    """Hourly: candidates past their stage's time limit."""
    from app.modules.identity import service as identity
    from app.modules.notifications import service as notifications

    for t in identity.tenant_ids():
        if notifications.sla_sweep(t):
            notifications.send_emails(t, digest=False)


@celery.task(name="notifications.digest")
def email_digest() -> None:
    """Daily: one email with the day's notifications, for people who chose that."""
    from app.core import events
    from app.modules.identity import service as identity
    from app.modules.notifications import service as notifications

    for t in identity.tenant_ids():
        notifications.send_emails(t, digest=True)
    events.prune()


@celery.task(name="comms.send_due")
def send_due() -> None:
    """Every minute: sequence emails that are due."""
    from app.modules.comms import service as comms
    from app.modules.identity import service as identity

    for t in identity.tenant_ids():
        comms.send_due(t)


@celery.task(name="comms.replies")
def check_replies() -> None:
    """Every 5 minutes: candidates' replies in connected mailboxes."""
    from app.modules.comms import service as comms
    from app.modules.identity import service as identity

    for t in identity.tenant_ids():
        comms.check_replies(t)
