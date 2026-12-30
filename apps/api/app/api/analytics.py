from datetime import datetime
from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Current
from app.modules.analytics import service as analytics
from app.modules.analytics.schemas import JobDashboard, MyWork, WorkspaceDashboard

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


@router.get("/dashboards/workspace")
def workspace_dashboard(current: Current, since: datetime | None = None,
                        until: datetime | None = None, bu_id: UUID | None = None,
                        team_id: UUID | None = None,
                        owner_id: UUID | None = None) -> WorkspaceDashboard:
    """Leadership numbers over the jobs the member can see, narrowed by the filters."""
    return analytics.workspace_dashboard(current, since, until, bu_id, team_id, owner_id)
