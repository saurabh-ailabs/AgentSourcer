"""Public sources in sourcing runs (PRD §9, SOURCING_AI_SPEC §4) and the workspace's GitHub
token. The sources are fakes behind httpx's mock transport; every person is synthetic."""

from collections.abc import Iterator
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.api.test_auth import browser
from app.api.test_candidates import job
from app.api.test_jobs import setup
from app.api.test_jobs import taxonomy as taxonomy  # noqa: F401 (fixture)
from app.api.test_org import LONDON, add_member, sign_in
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.api.test_processes import set_role
from app.api.test_sourcing import PERMS, by_name, sourcing_job
from app.core.config import settings
from app.core.tenant import tenant_session
from app.modules.connectors import sources
from app.modules.taxonomy.store import Concept, upsert

ADMIN = (*PERMS, "integrations.manage")
TOKEN = "ghp_" + "x" * 36
BRAVE = "BSA" + "k" * 28


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


@pytest.fixture
def python_skill() -> str:
    py = Concept("test:src-python", "Python", "knowledge")
    py.add("en", "Python", True)
    with create_engine(settings.migration_database_url).begin() as c:
        upsert(c, "skills", "esco_uri", [py])
        return str(c.execute(text("SELECT id FROM taxonomy.skills WHERE esco_uri ="
                                  " 'test:src-python'")).scalar_one())


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    """GitHub and Stack Exchange answering with made-up people in Mumbai. Records requests."""
    seen: list[httpx.Request] = []

    def answer(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        host, path = req.url.host, req.url.path
        if host == "api.github.com" and path == "/rate_limit":
            ok = req.headers.get("Authorization") == f"Bearer {TOKEN}"
            return httpx.Response(200 if ok else 401,
                                  json={"resources": {"core": {"limit": 5000 if ok else 60}}})
        if host == "api.github.com" and path == "/search/users":
            return httpx.Response(200, json={"items": [{"login": "kiran-dev"}]})
        if host == "api.github.com" and path == "/users/kiran-dev":
            return httpx.Response(200, json={
                "login": "kiran-dev", "id": 101, "type": "User", "name": "Kiran Test",
                "html_url": "https://github.com/kiran-dev", "location": "Mumbai, India",
                "email": "kiran.test@example.com", "bio": "Data engineer", "company": "@Acme"})
        if host == "api.github.com" and path == "/users/kiran-dev/repos":
            return httpx.Response(200, json=[{"language": "Python", "fork": False}] * 3)
        if host == "api.stackexchange.com" and path.endswith("/top-answerers/all_time"):
            return httpx.Response(200, json={"items": [
                {"user": {"user_id": 7}, "score": 300}], "quota_remaining": 100})
        if host == "api.stackexchange.com" and path.startswith("/2.3/users/"):
            return httpx.Response(200, json={"items": [{
                "user_id": 7, "display_name": "Neha Test", "location": "Mumbai",
                "link": "https://stackoverflow.com/users/7/neha-test"}], "quota_remaining": 99})
        if host == "api.search.brave.com":
            if req.headers.get("X-Subscription-Token") != BRAVE:
                return httpx.Response(401)
            return httpx.Response(200, json={"web": {"results": [
                {"url": "https://in.linkedin.com/in/farah-test", "title":
                 "Farah Test - Data Engineer - Initech | LinkedIn",
                 "description": "Mumbai, Maharashtra · <strong>SQL</strong>, Spark and Airflow."},
                {"url": "https://www.linkedin.com/company/initech", "title": "Initech | LinkedIn",
                 "description": "Company page"}]}})
        return httpx.Response(404)

    monkeypatch.setattr(sources, "transport", httpx.MockTransport(answer))
    return seen


def standard_run(client: TestClient, job_id: str) -> dict[str, Any]:
    r = client.post(f"/jobs/{job_id}/sourcing/runs",
                    json={"requested_count": 10, "depth": "standard"})
    assert r.status_code == 201, r.text
    out: dict[str, Any] = client.get(f"/sourcing/runs/{r.json()['id']}").json()
    assert out["run"]["status"] == "completed", out["run"]
    return out


def test_github_token_setting(client: TestClient, web: list[httpx.Request]) -> None:
    ws = setup(client, ADMIN)
    assert client.get("/settings/sources").json()["github"]["has_token"] is False
    r = client.put("/settings/sources/github", json={"token": "ghp_" + "y" * 36})
    assert r.status_code == 409 and "invalid_token" in r.text
    r = client.put("/settings/sources/github", json={"token": TOKEN})
    assert r.status_code == 200, r.text
    assert r.json()["github"]["has_token"] and r.json()["github"]["last4"] == "xxxx"
    with tenant_session(ws["tenant"]) as s:
        blob = s.execute(text("SELECT credentials_encrypted FROM connectors.connector_configs"
                              )).scalar_one()
    assert TOKEN.encode() not in bytes(blob)  # stored encrypted

    member = add_member(ws["tenant"])  # without integrations.manage
    set_role(ws["tenant"], member, "tenant", list(PERMS))
    sign_in(client, member)
    assert client.get("/settings/sources").status_code == 403
    assert client.delete("/settings/sources/github").status_code == 403

    setup(client, ADMIN)  # another workspace sees no token of the first
    assert client.get("/settings/sources").json()["github"]["has_token"] is False


def test_standard_run_finds_people_on_public_sources(
        client: TestClient, web: list[httpx.Request], python_skill: str) -> None:
    ws = setup(client, ADMIN)
    b = sourcing_job(client, ws, nice_skill_ids=[python_skill])

    # Bank only: no calls out.
    r = client.post(f"/jobs/{b}/sourcing/runs", json={"requested_count": 10})
    assert r.status_code == 201 and r.json()["depth"] == "bank"
    assert web == []

    results = standard_run(client, b)
    got = by_name(results)
    assert set(got) == {"Kiran Test", "Neha Test"}
    assert got["Kiran Test"]["sources"] == ["github"]
    assert got["Neha Test"]["sources"] == ["stackexchange"]
    assert results["run"]["stage_counts"]["external_new"] == 2
    gh = [q for q in web if q.url.host == "api.github.com"]
    assert gh and all("Authorization" not in q.headers for q in gh)  # free search, no token

    with tenant_session(ws["tenant"]) as s:
        rows = s.execute(text(
            "SELECT p.tenant_id, c.origin, (SELECT count(*) FROM bank.contact_points cp"
            " WHERE cp.profile_id = p.id) AS contacts FROM bank.candidates c"
            " JOIN bank.profiles p ON p.id = c.profile_id")).all()
    # The workspace doesn't share with the common bank: profiles stay private. No contacts.
    assert {(r.tenant_id, r.origin, r.contacts) for r in rows} == {(ws["tenant"], "sourcing", 0)}
    assert len(rows) == 2

    # A second run (Find more) doesn't copy them again; with a token GitHub gets it.
    assert client.put("/settings/sources/github", json={"token": TOKEN}).status_code == 200
    web.clear()
    r = client.post(f"/sourcing/runs/{results['run']['id']}/more")
    assert r.status_code == 201, r.text
    assert r.json()["depth"] == "standard"
    with tenant_session(ws["tenant"]) as s:
        assert s.execute(text("SELECT count(*) FROM bank.candidates")).scalar_one() == 2
    assert any(q.headers.get("Authorization") == f"Bearer {TOKEN}" for q in web
               if q.url.path == "/search/users")


def test_sharing_workspace_adds_to_common_bank(
        client: TestClient, web: list[httpx.Request], python_skill: str) -> None:
    ws = setup(client, ADMIN)
    with create_engine(settings.migration_database_url).begin() as c:
        c.execute(text("UPDATE identity.tenants SET shared_bank_access = true WHERE id = :t"),
                  {"t": ws["tenant"]})
    standard_run(client, sourcing_job(client, ws, nice_skill_ids=[python_skill]))
    with tenant_session(ws["tenant"]) as s:
        tenants = set(s.execute(text(
            "SELECT p.tenant_id FROM bank.candidates c JOIN bank.profiles p"
            " ON p.id = c.profile_id")).scalars())
    assert tenants == {None}

    other = setup(client, ADMIN)  # a non-sharing workspace reuses the shared profile
    standard_run(client, sourcing_job(client, other, nice_skill_ids=[python_skill]))
    with create_engine(settings.migration_database_url).connect() as c:
        assert c.execute(text("SELECT count(*) FROM bank.profiles p JOIN bank.source_records r"
                              " ON r.profile_id = p.id WHERE p.tenant_id IS NULL AND"
                              " r.external_id IN ('101', '7')")).scalar_one() == 2


def test_workspaces_with_access_source_from_the_common_bank(
        client: TestClient, web: list[httpx.Request], python_skill: str) -> None:
    sharing = setup(client, ADMIN)
    owner = create_engine(settings.migration_database_url)
    with owner.begin() as c:
        c.execute(text("UPDATE identity.tenants SET shared_bank_access = true WHERE id = :t"),
                  {"t": sharing["tenant"]})
    standard_run(client, sourcing_job(client, sharing, nice_skill_ids=[python_skill]))

    # Without access: a bank-only run finds nobody, and nothing is added to the workspace.
    closed = setup(client, ADMIN)
    r = client.post(f"/jobs/{sourcing_job(client, closed)}/sourcing/runs", json={})
    assert client.get(f"/sourcing/runs/{r.json()['id']}").json()["matches"] == []
    with tenant_session(closed["tenant"]) as s:
        assert s.execute(text("SELECT count(*) FROM bank.candidates")).scalar_one() == 0

    # With access: the same bank-only run finds them in the common bank (no calls out), and
    # only the people shown become candidates of the workspace.
    member = setup(client, ADMIN)
    with owner.begin() as c:
        c.execute(text("UPDATE identity.tenants SET shared_bank_access = true WHERE id = :t"),
                  {"t": member["tenant"]})
    web.clear()
    r = client.post(f"/jobs/{sourcing_job(client, member, nice_skill_ids=[python_skill])}"
                    "/sourcing/runs", json={})
    results = client.get(f"/sourcing/runs/{r.json()['id']}").json()
    assert web == []
    got = by_name(results)
    assert set(got) == {"Kiran Test", "Neha Test"}
    assert all(m["sources"] == ["common"] for m in got.values())
    with tenant_session(member["tenant"]) as s:
        rows = s.execute(text("SELECT id, origin FROM bank.candidates")).all()
    assert {(r.id, r.origin) for r in rows} == {
        (UUID(m["candidate_id"]), "bank") for m in got.values()}
    m = got["Kiran Test"]
    r = client.post(f"/sourcing/matches/{m['id']}/decision", json={"decision": "accepted"})
    assert r.status_code == 200 and r.json()["in_pipeline"]


def test_xray_runs_only_with_a_key_and_keeps_snippets_private(
        client: TestClient, web: list[httpx.Request]) -> None:
    ws = setup(client, ADMIN)
    with create_engine(settings.migration_database_url).begin() as c:
        c.execute(text("UPDATE identity.tenants SET shared_bank_access = true WHERE id = :t"),
                  {"t": ws["tenant"]})
    b = sourcing_job(client, ws)
    standard_run(client, b)
    assert not any(q.url.host == "api.search.brave.com" for q in web)  # no key: no X-ray

    assert client.put("/settings/sources/xray", json={"token": "BSA" + "z" * 28}
                      ).status_code == 409
    r = client.put("/settings/sources/xray", json={"token": BRAVE})
    assert r.status_code == 200 and r.json()["xray"]["has_token"]
    assert r.json()["github"]["has_token"] is False
    web.clear()
    got = by_name(standard_run(client, sourcing_job(client, ws)))
    farah = got["Farah Test"]
    assert farah["sources"] == ["xray"] and farah["current_title"] == "Data Engineer"
    assert farah["coverage"][0]["status"] == "present"
    queries = [q.url.params["q"] for q in web if q.url.host == "api.search.brave.com"]
    assert queries and queries[0] == 'site:linkedin.com/in "Data Engineer" "SQL" "Mumbai"'
    with tenant_session(ws["tenant"]) as s:  # a snippet never goes to the common bank
        row = s.execute(text(
            "SELECT p.tenant_id, r.raw FROM bank.candidates c JOIN bank.profiles p ON"
            " p.id = c.profile_id JOIN bank.source_records r ON r.profile_id = p.id"
            " WHERE r.connector_key = 'xray'")).one()
    assert row.tenant_id == ws["tenant"] and set(row.raw) == {"title", "snippet"}

    assert client.delete("/settings/sources/xray").json()["xray"]["has_token"] is False


def test_a_source_that_says_stop_does_not_fail_the_run(
        client: TestClient, monkeypatch: pytest.MonkeyPatch, python_skill: str) -> None:
    def answer(req: httpx.Request) -> httpx.Response:
        if req.url.host == "api.github.com":
            return httpx.Response(403, json={"message": "API rate limit exceeded"})
        return httpx.Response(200, json={"items": [], "backoff": 10})

    monkeypatch.setattr(sources, "transport", httpx.MockTransport(answer))
    ws = setup(client, ADMIN)
    results = standard_run(client, sourcing_job(client, ws, nice_skill_ids=[python_skill]))
    assert results["matches"] == [] and results["run"]["stage_counts"]["external_found"] == 0


def test_sources_follow_the_job_country_and_role(
        client: TestClient, web: list[httpx.Request], python_skill: str) -> None:
    ws = setup(client, ADMIN)
    mumbai = sourcing_job(client, ws, nice_skill_ids=[python_skill])  # Data Engineer, India

    def suggested(job_id: str) -> list[tuple[str, str | None]]:
        view = client.get(f"/jobs/{job_id}/sourcing").json()
        return [(c["key"], c["needs"]) for c in view["sources"] if c["recommended"]]

    # India first (Naukri needs the workspace's account, X-ray a key), then the tech boosts.
    assert suggested(mumbai) == [("naukri", "account"), ("xray", "key"), ("github", None),
                                 ("stackexchange", None)]
    r = client.post(f"/jobs/{mumbai}/sourcing/runs",
                    json={"requested_count": 10, "depth": "standard", "sources": ["naukri"]})
    assert r.status_code == 422  # not connected: it can't run

    # Only the sources picked for the run are asked.
    r = client.post(f"/jobs/{mumbai}/sourcing/runs",
                    json={"requested_count": 10, "depth": "standard", "sources": ["github"]})
    assert r.status_code == 201 and r.json()["sources"] == ["github"]
    assert {q.url.host for q in web} == {"api.github.com"}

    # With a key X-ray is suggested and searches in the job's country.
    assert client.put("/settings/sources/xray", json={"token": BRAVE}).status_code == 200
    assert ("xray", None) in suggested(mumbai)
    web.clear()
    standard_run(client, sourcing_job(client, ws, title="Account manager"))
    brave = [q for q in web if q.url.host == "api.search.brave.com"]
    assert brave and all(q.url.params["country"] == "IN" for q in brave)
    assert not any(q.url.host == "api.github.com" for q in web)  # not a tech role

    # A country without its own row falls back to the default; research roles add ORCID.
    london = job(client, ws, title="Research scientist", status="open", description="Study.",
                 exp_min=2, exp_max=6, work_mode="hybrid", location_ids=[LONDON])
    assert [k for k, _ in suggested(london)] == ["xray", "orcid"]

    # A workspace's own rows for a region replace the defaults.
    with tenant_session(ws["tenant"]) as s:
        s.execute(text("INSERT INTO connectors.region_connector_map (id, tenant_id, region_code,"
                       " connector_key, position) VALUES (gen_random_uuid(), :t, 'IN', 'github',"
                       " 1)"), {"t": ws["tenant"]})
    assert suggested(mumbai)[0] == ("github", None) and ("naukri", "account") not in \
        suggested(mumbai)

    setup(client, ADMIN)  # another workspace: not its job, and not its rows
    assert client.get(f"/jobs/{mumbai}/sourcing").status_code == 404


def test_job_board_account_setting(client: TestClient, python_skill: str) -> None:
    ws = setup(client, ADMIN)
    mumbai = sourcing_job(client, ws, nice_skill_ids=[python_skill])
    secret = "resdex-secret-" + "q" * 20
    r = client.put("/settings/sources/accounts/naukri",
                   json={"account_id": "client-123", "secret": secret})
    assert r.status_code == 200, r.text
    assert r.json()["naukri"]["has_token"] and r.json()["naukri"]["last4"] == "qqqq"
    assert secret not in r.text and "client-123" not in r.text
    with tenant_session(ws["tenant"]) as s:
        blob = s.execute(text("SELECT credentials_encrypted FROM connectors.connector_configs"
                              " WHERE connector_key = 'naukri'")).scalar_one()
    assert secret.encode() not in bytes(blob) and b"client-123" not in bytes(blob)
    assert client.put("/settings/sources/accounts/github",
                      json={"account_id": "x", "secret": secret}).status_code == 422

    # Saved but not searchable yet: still can't be picked for a run.
    view = client.get(f"/jobs/{mumbai}/sourcing").json()
    assert {c["key"]: c["needs"] for c in view["sources"]}["naukri"] == "connector"
    r = client.post(f"/jobs/{mumbai}/sourcing/runs",
                    json={"requested_count": 10, "depth": "standard", "sources": ["naukri"]})
    assert r.status_code == 422

    assert client.delete("/settings/sources/naukri").json()["naukri"]["has_token"] is False
    client.put("/settings/sources/accounts/naukri", json={"account_id": "c", "secret": secret})

    member = add_member(ws["tenant"])  # without integrations.manage
    set_role(ws["tenant"], member, "tenant", list(PERMS))
    sign_in(client, member)
    assert client.put("/settings/sources/accounts/naukri",
                      json={"account_id": "a", "secret": secret}).status_code == 403
    assert client.delete("/settings/sources/naukri").status_code == 403

    setup(client, ADMIN)  # another workspace sees no account of the first
    assert client.get("/settings/sources").json()["naukri"]["has_token"] is False
    with tenant_session(ws["tenant"]) as s:  # and the first one's account is still there
        assert s.execute(text("SELECT count(*) FROM connectors.connector_configs"
                              " WHERE connector_key = 'naukri'")).scalar_one() == 1
