from datetime import datetime
from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Current
from app.modules.analytics import service as analytics
from app.modules.analytics.schemas import JobDashboard, MyWork

router = APIRouter(tags=["analytics"])


@router.get("/home")
def my_work(current: Current) -> MyWork:
    """The Home screen: my open jobs, candidates needing action, my runs and events."""
    return analytics.my_work(current)


@router.get("/jobs/{job_id}/dashboard")
def job_dashboard(job_id: UUID, current: Current, since: datetime | None = None,
                  until: datetime | None = None) -> JobDashboard:
    """The job's numbers for candidates added in the range (all time without one)."""
    return analytics.job_dashboard(current, job_id, since, until)
