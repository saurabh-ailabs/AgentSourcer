"""The audit log screen (PRD §5.6): filters, paging, export, who may read it. Synthetic data."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.api.test_auth import browser
from app.api.test_candidates import ALL, ASHA, add, job
from app.api.test_jobs import setup
from app.api.test_jobs import taxonomy as taxonomy  # noqa: F401 (fixture)
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.api.test_processes import set_role
from app.modules.compliance import service as compliance

AUDITOR = (*ALL, "audit.view")


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def test_filters_names_paging_and_export(client: TestClient,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    ws = setup(client, AUDITOR)
    j = job(client, ws)
    cid = add(client, j, candidate=ASHA).json()["candidate_id"]
    client.get(f"/candidates/{cid}")  # contacts shown: logged

    log = client.get("/settings/audit").json()["items"]
    actions = [e["action"] for e in log]
    assert "auth.sign_in" in actions and "job.created" in actions
    seen = next(e for e in log if e["action"] == "candidate.contacts_viewed")
    assert seen["object_name"] == "Asha Rao"
    assert seen["actor_name"] and seen["actor_type"] == "user"
    made = next(e for e in log if e["action"] == "job.created")
    assert made["object_name"] == "Data Engineer"

    one = client.get("/settings/audit", params={"object_type": "job", "object_id": j}).json()
    assert {e["object_id"] for e in one["items"]} == {j}
    assert client.get("/settings/audit", params={"action": "nope"}).json()["items"] == []
    future = client.get("/settings/audit", params={"since": "2999-01-01T00:00:00Z"}).json()
    assert future["items"] == []

    monkeypatch.setattr(compliance, "AUDIT_PAGE", 2)  # paging walks every entry once
    pages, cursor = [], None
    while True:
        page = client.get("/settings/audit", params={"cursor": cursor} if cursor else {}).json()
        pages += [e["id"] for e in page["items"]]
        if not (cursor := page["next_cursor"]):
            break
    assert pages == [e["id"] for e in log] and len(pages) > 2

    csv = client.post("/settings/audit/export", json={"action": "job.created"})
    assert csv.status_code == 200 and "Data Engineer" in csv.text
    assert client.get("/settings/audit", params={"action": "audit.exported"}).json()["items"]


def test_only_auditors_and_only_their_workspace(client: TestClient) -> None:
    ws = setup(client, AUDITOR)
    j = job(client, ws)
    set_role(ws["tenant"], ws["user"], "team", list(AUDITOR))  # no whole-workspace reach
    assert client.get("/settings/audit").status_code == 403
    set_role(ws["tenant"], ws["user"], "tenant", list(ALL))  # no audit.view
    assert client.get("/settings/audit").status_code == 403
    assert client.post("/settings/audit/export", json={}).status_code == 403

    setup(client, AUDITOR)  # an auditor in another workspace sees none of it
    other = client.get("/settings/audit", params={"object_id": j}).json()
    assert other["items"] == []
