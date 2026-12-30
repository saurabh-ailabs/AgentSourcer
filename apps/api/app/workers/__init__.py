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
                   beat_schedule={"retention-purge": {"task": "compliance.purge",
                                                      "schedule": crontab(hour=3, minute=0)}})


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
