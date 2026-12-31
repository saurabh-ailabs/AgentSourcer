"""Job dashboard and Home (PRD §11.1, §11.5): the numbers follow the moves. Synthetic data."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.test_auth import browser
from app.api.test_candidates import ASHA, add, job
from app.api.test_jobs import OPEN
from app.api.test_jobs import taxonomy as taxonomy  # noqa: F401 (fixture)
from app.api.test_notifications import PERMS, full_setup
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.api.test_processes import set_role
from app.core.tenant import tenant_session


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def _move(client: TestClient, entry: dict[str, Any], stages: dict[str, str], *to: str) -> None:
    for name in to:
        r = client.patch(f"/pipeline-entries/{entry['id']}", json={"stage_id": stages[name]})
        assert r.status_code == 200, r.text


def test_funnel_times_sources_and_home(client: TestClient) -> None:
    ws = full_setup(client)
    set_role(ws["tenant"], ws["user"], "tenant", [*PERMS, "dashboards.view"])
    stages = {st["name"]: st["id"] for st in ws["process"]["stages"]}
    j = job(client, ws, title="Data Engineer", **OPEN)
    people = [add(client, j, candidate={**ASHA, "full_name": n, "email": f"{n[0]}x@example.com",
                                        "phone": None, "links": []}).json()
              for n in ("Asha Rao", "Bina Test", "Chitra Test", "Dev Sample")]
    a, b, c, d = people
    _move(client, b, stages, "Screening", "Rejected")
    _move(client, c, stages, "Screening", "Interview", "Offer", "Hired")
    _move(client, d, stages, "Screening")
    with tenant_session(ws["tenant"]) as s:  # Chitra sat 4 days in Sourced; Dev is overdue
        s.execute(text("UPDATE workspace.stage_moves SET moved_at = now() - interval '4 days'"
                       " WHERE pipeline_entry_id = :e AND from_stage_id IS NULL"), {"e": c["id"]})
        s.execute(text("UPDATE workspace.pipeline_entries SET stage_entered_at ="
                       " now() - interval '6 days' WHERE id = :e"), {"e": d["id"]})

    r = client.get(f"/jobs/{j}/dashboard")
    assert r.status_code == 200, r.text
    dash = r.json()
    funnel = {f["name"]: f for f in dash["funnel"]}
    assert "Rejected" not in funnel  # a way out, not a step
    assert [funnel[n]["reached"] for n in ("Sourced", "Screening", "Assessment", "Hired")] \
        == [4, 3, 1, 1]
    assert funnel["Screening"]["conversion"] == pytest.approx(0.75)
    assert (funnel["Screening"]["dropped"], funnel["Screening"]["now"]) == (1, 1)
    assert funnel["Sourced"]["now"] == 1
    times = {t["name"]: t for t in dash["times"]}
    assert times["Sourced"]["stays"] == 3 and times["Sourced"]["avg_days"] == pytest.approx(
        1.3, abs=0.1)
    assert times["Screening"]["breaches"] == 1
    assert dash["sources"] == [{"source": "manual", "added": 4, "advanced": 3, "hired": 1}]
    assert dash["openings"]["hired"] == 1 and dash["total"] == 4
    assert sum(dash["scores"]) == 4
    assert dash["sourcing"] == {"runs": 0, "found": 0, "accepted": 0}
    later = client.get(f"/jobs/{j}/dashboard", params={"since": "2999-01-01T00:00:00Z"}).json()
    assert later["total"] == 0 and later["funnel"][0]["reached"] == 0

    home = client.get("/home").json()
    mine = next(x for x in home["jobs"] if x["id"] == j)
    assert (mine["active"], mine["overdue"], mine["new_this_week"]) == (2, 1, 4)
    assert [x["candidate_name"] for x in home["due"]] == ["Dev Sample"]
    assert home["can_create_job"] is True

    w = client.get("/dashboards/workspace").json()
    assert (w["open_jobs"], w["hires"], w["offers"], w["offer_acceptance"]) == (1, 1, 1, 1.0)
    assert w["health"] == {"active": 2, "overdue": 1}
    assert [(p["added"], p["moved"], p["hired"]) for p in w["people"]] == [(4, 7, 1)]
    assert w["sources"] == [{"source": "manual", "added": 4, "advanced": 3, "hired": 1}]
    steps = {f["type"]: f["reached"] for f in w["funnel"]}
    assert (steps["sourced"], steps["screening"], steps["offer"], steps["hired"]) == (4, 3, 1, 1)
    assert sum(w["scores"]) == 4 and w["unit"] == "month" and w["previous"] is None
    assert sum(p["hires"] for p in w["trend"]) == 1 and sum(p["added"] for p in w["trend"]) == 4
    row = w["jobs"][0]
    assert (row["title"], row["active"], row["overdue"], row["hired"]) == ("Data Engineer", 2, 1, 1)
    assert row["added"] == 4
    assert [x["candidate_name"] for x in w["due"]] == ["Dev Sample"]
    assert [(b["name"], b["jobs"], b["active"], b["hired"]) for b in w["places"]] \
        == [("Mumbai", 1, 2, 1)]
    assert [(b["jobs"], b["active"]) for b in w["units"]] == [(1, 2)] and w["units"][0]["name"]
    wait = {c["type"]: c for c in row["waits"]}
    assert wait["sourced"]["avg_days"] is not None and wait["screening"]["overdue"] == 1
    assert w["bank_trend"][-1]["total"] == 4
    recent = client.get("/dashboards/workspace", params={"since": "2020-01-01T00:00:00Z"}).json()
    assert recent["previous"]["hires"] == 0 and recent["hires"] == 1
    assert client.get("/dashboards/workspace", params={"job_id": j}).json()["hires"] == 1
    assert (w["bank"]["total"], w["bank"]["added"]) == (4, 4)
    assert w["time_to_hire_days"] is not None
    nobody = client.get("/dashboards/workspace", params={"owner_id": a["candidate_id"]}).json()
    assert (nobody["open_jobs"], nobody["hires"], nobody["people"]) == (0, 0, [])

    set_role(ws["tenant"], ws["user"], "tenant", ["candidates.view"])  # no dashboards.view
    assert client.get(f"/jobs/{j}/dashboard").status_code == 403
    assert client.get("/dashboards/workspace").status_code == 403

    other_ws = full_setup(client)  # someone in another workspace
    set_role(other_ws["tenant"], other_ws["user"], "tenant", [*PERMS, "dashboards.view"])
    assert client.get(f"/jobs/{j}/dashboard").status_code == 404
    assert client.get("/dashboards/workspace").json()["hires"] == 0
    other = client.get("/home").json()
    assert other["jobs"] == [] and other["due"] == []
    theirs = client.get("/dashboards/workspace").json()
    assert theirs["jobs"] == [] and theirs["due"] == [] and theirs["places"] == []


def test_dashboard_layouts(client: TestClient) -> None:
    ws = full_setup(client)
    set_role(ws["tenant"], ws["user"], "tenant", [*PERMS, "dashboards.view"])
    widgets = [{"id": "kpis", "size": "xl"}, {"id": "funnel", "size": "m"}]
    r = client.post("/dashboards/layouts", json={"name": "  My  view ", "widgets": widgets})
    assert r.status_code == 201, r.text
    lay = r.json()
    assert (lay["name"], lay["widgets"], lay["mine"]) == ("My view", widgets, True)
    assert client.post("/dashboards/layouts", json={
        "name": "x", "widgets": [{"id": "nope", "size": "m"}]}).status_code == 422
    lid = lay["id"]
    assert client.patch(f"/dashboards/layouts/{lid}", json={
        "widgets": widgets[:1], "name": "Mine"}).status_code == 204
    assert client.get("/dashboards/layouts").json()[0]["widgets"] == widgets[:1]
    # A saved search is not a layout.
    search = client.post("/bank/saved-searches", json={"name": "s", "filter": {}}).json()
    assert client.delete(f"/dashboards/layouts/{search['id']}").status_code == 404

    other_ws = full_setup(client)  # another workspace can't see or change it
    set_role(other_ws["tenant"], other_ws["user"], "tenant", [*PERMS, "dashboards.view"])
    assert client.get("/dashboards/layouts").json() == []
    assert client.patch(f"/dashboards/layouts/{lid}", json={"name": "x"}).status_code == 404
    assert client.delete(f"/dashboards/layouts/{lid}").status_code == 404
