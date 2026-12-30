"""Privacy requests (PRD §9.5): export, permanent delete, the block list and the nightly
retention clean-up. Synthetic data only."""

from collections.abc import Iterator
from typing import Any

import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.test_auth import browser
from app.api.test_candidates import ALL, ASHA, add, job
from app.api.test_imports import start, xlsx
from app.api.test_jobs import setup
from app.api.test_jobs import taxonomy as taxonomy  # noqa: F401 (fixture)
from app.api.test_org import add_member, sign_in
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.api.test_processes import set_role
from app.core import files
from app.core.config import settings
from app.core.tenant import tenant_session
from app.modules.bank import service as bank
from app.modules.bank.schemas import ExternalProfile
from app.modules.compliance import service as compliance

PRIVACY = (*ALL, "data.export", "users.manage")


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def _count(tenant: Any, table: str) -> int:
    """This workspace's rows (common-bank rows from other tests are visible too)."""
    with tenant_session(tenant) as s:
        return int(s.execute(text(f"SELECT count(*) FROM {table} WHERE tenant_id = :t"),
                             {"t": tenant}).scalar_one())


def test_export_then_delete_removes_everything_and_blocks_a_re_add(client: TestClient) -> None:
    ws = setup(client, PRIVACY)
    t, j = ws["tenant"], job(client, ws)
    entry = add(client, j, candidate=ASHA, note="Met at the meetup.").json()
    cid = entry["candidate_id"]
    with tenant_session(t) as s:  # a resume on file
        fid = files.put(s, t, ws["user"], "cv.pdf", "application/pdf", b"%PDF-1 test", "resume")
        bank.attach_file(s, t, cid, fid)
        key = s.execute(text("SELECT storage_key FROM core.files WHERE id = :f"),
                        {"f": fid}).scalar_one()

    out = client.get(f"/candidates/{cid}/export").json()
    assert out["candidate"]["full_name"] == "Asha Rao"
    assert {c["kind"] for c in out["candidate"]["contacts"]} == {"email", "phone"}
    assert [x["job_title"] for x in out["jobs"]] == ["Data Engineer"]
    assert [n["body"] for n in out["notes"]] == ["Met at the meetup."]
    assert [r["filename"] for r in out["candidate"]["resumes"]] == ["cv.pdf"]

    assert client.delete(f"/candidates/{cid}").status_code == 204
    assert client.get(f"/candidates/{cid}").status_code == 404
    for table in ("bank.candidates", "bank.profiles", "bank.contact_points",
                  "bank.profile_links", "workspace.pipeline_entries", "workspace.notes",
                  "core.files"):
        assert _count(t, table) == 0, table
    with pytest.raises(ClientError):  # the stored object is gone too
        files._s3().head_object(Bucket=settings.s3_bucket, Key=key)

    # Blocked by email, phone (written the local way) or profile link.
    for again in (ASHA, {"full_name": "A R", "phone": "098765 43210"},
                  {"full_name": "A R", "links": ["linkedin.com/in/Asha-Rao-Test"]}):
        r = add(client, j, candidate=again)
        assert (r.status_code, r.json()["detail"]) == (409, "suppressed")
    # An import skips the blocked row and adds the rest.
    imp = start(client, xlsx([["Name", "Email"], ["Asha Rao", "asha.rao@example.com"],
                              ["Uma Pillai", "uma.pillai@example.com"]]), target="bank")
    client.put(f"/imports/{imp['id']}/mapping", json={"mapping": imp["mapping"]})
    client.post(f"/imports/{imp['id']}/run")
    imp = client.get(f"/imports/{imp['id']}").json()
    assert (imp["added"], imp["failed"]) == (1, 1)

    page = client.get("/settings/privacy").json()
    assert sorted(b["kind"] for b in page["blocks"]) == ["email", "phone", "url"]
    assert {b["reason"] for b in page["blocks"]} == {"deleted"}
    assert [r["type"] for r in page["requests"]] == ["delete", "export"]
    assert page["requests"][0]["status"] == "completed"


def test_block_list_by_hand(client: TestClient) -> None:
    ws = setup(client, PRIVACY)
    j = job(client, ws)
    person = {"full_name": "Ravi Kumar", "email": "ravi.k@example.com"}
    r = client.post("/settings/privacy/blocks", json={"kind": "email",
                                                      "value": " Ravi.K@Example.com "})
    assert r.status_code == 204
    assert add(client, j, candidate=person).json()["detail"] == "suppressed"
    block = client.get("/settings/privacy").json()["blocks"][0]
    assert (block["reason"], block["platform"]) == ("requested", False)
    assert client.delete(f"/settings/privacy/blocks/{block['id']}").status_code == 204
    assert add(client, j, candidate=person).status_code == 201


def test_permission_scope_and_isolation(client: TestClient) -> None:
    ws = setup(client, PRIVACY)
    cid = add(client, job(client, ws), candidate=ASHA).json()["candidate_id"]
    client.post("/settings/privacy/blocks", json={"kind": "phone", "value": "+91 90000 11111"})
    block = client.get("/settings/privacy").json()["blocks"][0]["id"]

    set_role(ws["tenant"], ws["user"], "tenant", list(ALL))  # no data.export
    assert client.get(f"/candidates/{cid}/export").status_code == 403
    assert client.delete(f"/candidates/{cid}").status_code == 403
    assert client.get("/settings/privacy").status_code == 403
    lead = add_member(ws["tenant"])  # data.export, but one business unit only
    set_role(ws["tenant"], lead, "bu", ["candidates.view", "data.export"])
    sign_in(client, lead)
    assert client.delete(f"/candidates/{cid}").status_code == 403

    setup(client, PRIVACY)  # another workspace
    assert client.get(f"/candidates/{cid}/export").status_code == 404
    assert client.delete(f"/candidates/{cid}").status_code == 404
    assert client.delete(f"/settings/privacy/blocks/{block}").status_code == 404
    assert client.get("/settings/privacy").json()["blocks"] == []
    assert _count(ws["tenant"], "bank.candidates") == 1


def _found(name: str) -> ExternalProfile:
    return ExternalProfile(connector_key="github", external_id=name,
                           url=f"https://github.com/{name}", full_name=name,
                           raw={"bio": "builds data pipelines"}, retention_days=30)


def test_sourcing_skips_blocked_profiles(client: TestClient) -> None:
    ws = setup(client, PRIVACY)
    client.post("/settings/privacy/blocks", json={"kind": "url",
                                                  "value": "https://github.com/blocked-dev/"})
    with tenant_session(ws["tenant"]) as s:
        kept = compliance.allowed_external(s, [_found("blocked-dev"), _found("open-dev")])
    assert [x.external_id for x in kept] == ["open-dev"]


def test_nightly_purge_removes_expired_sourced_people_outside_pipelines(
        client: TestClient) -> None:
    ws = setup(client, PRIVACY)
    t, j = ws["tenant"], job(client, ws)
    with tenant_session(t) as s:
        stored = bank.store_external(s, t, ws["user"], [_found("old-dev"), _found("hired-dev")],
                                     shared=False)
        s.execute(text("UPDATE bank.source_records SET retention_until = current_date - 1"))
    old, hired = (x.candidate_id for x in stored)
    assert add(client, j, existing_id=str(hired)).status_code == 201

    assert compliance.purge(t) == 1
    with tenant_session(t) as s:
        left = s.execute(text("SELECT c.id, r.raw FROM bank.candidates c JOIN"
                              " bank.source_records r ON r.profile_id = c.profile_id")).all()
    assert [(r.id, r.raw) for r in left] == [(hired, {})]  # kept, raw payload cleared
    assert old not in {r.id for r in left}
