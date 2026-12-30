"""Clash warnings (PRD §6.8): who else is working a candidate. Synthetic data only."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.test_auth import browser
from app.api.test_bank import EVERYTHING
from app.api.test_candidates import ASHA, add, job
from app.api.test_jobs import setup
from app.api.test_org import add_member
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.core.tenant import tenant_session


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def test_clash_shows_other_peoples_active_jobs(client: TestClient) -> None:
    ws = setup(client, EVERYTHING)
    mine = job(client, ws, title="Backend Engineer")
    theirs = job(client, ws, title="Data Engineer")
    asha = add(client, theirs, candidate=ASHA).json()["candidate_id"]
    assert add(client, mine, existing_id=asha).status_code == 201
    other = add_member(ws["tenant"])
    with tenant_session(ws["tenant"]) as s:  # Data Engineer is someone else's job now
        s.execute(text("UPDATE workspace.jobs SET owner_id = :u WHERE id = :j"),
                  {"u": other, "j": theirs})

    first_stage = ws["process"]["stages"][0]["name"]
    assert client.get(f"/candidates/{asha}").json()["clashes"] == [
        {"job_id": theirs, "job_title": "Data Engineer", "stage_name": first_stage,
         "owner_name": "Second User"}]
    row = client.get(f"/jobs/{mine}/candidates").json()[0]
    assert [c["job_id"] for c in row["clashes"]] == [theirs]
    # My own other job is no clash, nor is the job being looked at.
    assert client.get(f"/jobs/{theirs}/candidates").json()[0]["clashes"] == []
    bank_row = client.post("/bank/search", json={"filter": {}}).json()["rows"][0]
    assert [c["job_id"] for c in bank_row["clashes"]] == [theirs]

    third = job(client, ws, title="QA Lead")
    out = client.post("/bank/add-to-job", json={"ids": [asha], "job_id": third}).json()
    assert out["added"] == 1 and out["clashed"] == 1

    # Done with in their job (rejected), or the job closed: no longer a clash.
    with tenant_session(ws["tenant"]) as s:
        s.execute(text("UPDATE workspace.pipeline_entries SET outcome = 'rejected'"
                       " WHERE job_id = :j"), {"j": theirs})
    assert client.get(f"/candidates/{asha}").json()["clashes"] == []
