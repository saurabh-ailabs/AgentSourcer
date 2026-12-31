from datetime import datetime
from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Current
from app.modules.analytics import service as analytics
from app.modules.analytics.schemas import (
    JobDashboard,
    Layout,
    LayoutIn,
    LayoutUpdate,
    MyWork,
    WorkspaceDashboard,
)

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
                        team_id: UUID | None = None, owner_id: UUID | None = None,
                        job_id: UUID | None = None,
                        event_id: UUID | None = None) -> WorkspaceDashboard:
    """Leadership numbers over the jobs the member can see, narrowed by the filters."""
    return analytics.workspace_dashboard(current, since, until, bu_id, team_id, owner_id,
                                         job_id, event_id)


@router.get("/dashboards/layouts")
def layouts(current: Current) -> list[Layout]:
    """The member's saved dashboard layouts and those shared with their teams."""
    return analytics.layouts(current)


@router.post("/dashboards/layouts", status_code=201)
def save_layout(body: LayoutIn, current: Current) -> Layout:
    return analytics.save_layout(current, body)


@router.patch("/dashboards/layouts/{layout_id}", status_code=204)
def update_layout(layout_id: UUID, body: LayoutUpdate, current: Current) -> None:
    """Only the owner changes a layout (404 for anyone else)."""
    analytics.update_layout(current, layout_id, body)


@router.delete("/dashboards/layouts/{layout_id}", status_code=204)
def delete_layout(layout_id: UUID, current: Current) -> None:
    analytics.delete_layout(current, layout_id)
