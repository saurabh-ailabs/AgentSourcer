"""Celery app (ARCHITECTURE §3). Start: celery -A app.workers worker -l info
(on Windows add --pool=solo). Tasks get the tenant from their payload, never from a request."""

from uuid import UUID

from celery import Celery

from app.core.config import settings

celery = Celery("app", broker=settings.redis_url)
celery.conf.update(task_acks_late=True, worker_prefetch_multiplier=1,
                   task_serializer="json", accept_content=["json"])


@celery.task(name="intake.parse_resume", autoretry_for=(ConnectionError,), max_retries=3,
             retry_backoff=True)
def parse_resume(tenant_id: str, parse_id: str) -> None:
    from app.modules.intake import service as intake

    intake.process_resume(UUID(tenant_id), UUID(parse_id))
