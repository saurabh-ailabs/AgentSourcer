"""Careers page and applications (PRD §6.7): publish, apply without signing in, dedupe,
referrals, spam checks, privacy delete, isolation. Synthetic people only; the AI is a fake."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.test_auth import browser
from app.api.test_bank import EVERYTHING
from app.api.test_candidates import job
from app.api.test_jobs import OPEN, setup
from app.api.test_jobs import taxonomy as taxonomy  # noqa: F401 (fixture)
from app.api.test_org import add_member, sign_in
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.api.test_processes import set_role
from app.api.test_resumes import DOCX, LINES, docx_bytes, fake_llm  # noqa: F401 (fixture)
from app.core.config import settings
from app.core.tenant import tenant_session
from app.workers import dispatch_events

PERMS = (*EVERYTHING, "careers.manage")
NOTICE = {"published": True, "privacy_notice_url": "https://example.com/privacy"}
ASHA = {"full_name": "Asha Verma", "email": "asha.verma.test@example.com",
        "phone": "+91 98200 55501", "consent": True}


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def slug_of(ws: dict[str, Any]) -> str:
    return f"ws-{ws['tenant']}"


def public_job(client: TestClient, ws: dict[str, Any], questions: list[Any] | None = None) -> str:
    """Publish the page and one open public job; returns the job id."""
    assert client.put("/settings/careers", json=NOTICE).status_code == 200
    j = job(client, ws, **OPEN)
    r = client.put(f"/jobs/{j}/posting", json={"is_public": True, "questions": questions or []})
    assert r.status_code == 200, r.text
    return j


def job_path(path: str) -> str:
    """/careers/<slug>/<job-slug> → the API's /public/careers/<slug>/jobs/<job-slug>."""
    _, _, slug, job_slug = path.split("?")[0].split("/")
    return f"/public/careers/{slug}/jobs/{job_slug}"


def post(client: TestClient, path: str, form: dict[str, Any], data: bytes | None = None,
         mime: str = DOCX) -> Any:
    return client.post(f"{job_path(path)}/apply", data={"data": json.dumps(form)},
                       files={"resume": ("cv.docx", data or docx_bytes(LINES), mime)})


def entries(client: TestClient, j: str) -> list[dict[str, Any]]:
    return list(client.get(f"/jobs/{j}/candidates").json())


def test_publish_and_apply(client: TestClient, fake_llm: list[dict[str, str]]) -> None:  # noqa: F811
    ws = setup(client, PERMS)
    slug = slug_of(ws)
    assert client.get(f"/public/careers/{slug}").status_code == 404  # not published yet
    bad = client.put("/settings/careers", json={"published": True})
    assert bad.status_code == 422  # the consent box needs a privacy notice to link to
    j = public_job(client, ws, [{"id": "q1", "label": "Notice period?", "required": True}])
    job(client, ws)  # a draft: never listed

    page = client.get(f"/public/careers/{slug}").json()
    assert [x["title"] for x in page["jobs"]] == ["Data Engineer"]
    path = client.get(f"/jobs/{j}/posting").json()["path"]
    detail = client.get(job_path(path)).json()
    assert detail["questions"][0]["label"] == "Notice period?"
    assert detail["privacy_notice_url"] == NOTICE["privacy_notice_url"]
    assert "salary_min" not in detail and "owner_id" not in detail

    assert post(client, path, {**ASHA, "consent": False}).status_code == 409
    assert post(client, path, ASHA).json()["detail"] == "answer_required"
    assert post(client, path, ASHA, b"MZ", "application/x-msdownload").status_code == 409
    r = post(client, path, {**ASHA, "answers": {"q1": "30 days"}})
    assert r.status_code == 202, r.text

    got = entries(client, j)
    assert len(got) == 1 and got[0]["source"] == "careers"
    cand = got[0]["candidate"]
    assert cand["full_name"] == "Asha Verma"
    # The resume filled in the rest in the background (the fake AI read it).
    assert cand["current_title"] == "Data Engineer" and cand["current_company"] == "Acme Analytics"
    assert got[0]["match"] is not None  # scored against the job like everyone in it
    apps = client.get(f"/candidates/{cand['id']}/applications").json()
    assert apps[0]["answers"] == [{"question": "Notice period?", "answer": "30 days"}]
    dispatch_events()  # the job's owner hears about it
    news = client.get("/notifications").json()["items"]
    assert news[0]["type"] == "new_applicant" and news[0]["candidate_name"] == "Asha Verma"

    # Applying again with the same email is the same person: no copy, no second entry.
    assert post(client, path, {**ASHA, "answers": {"q1": "15 days"}}).status_code == 202
    assert len(entries(client, j)) == 1
    assert len(client.get(f"/candidates/{cand['id']}/applications").json()) == 2


def test_referral_link(client: TestClient) -> None:
    ws = setup(client, PERMS)
    j = public_job(client, ws)
    link = client.post(f"/jobs/{j}/referral-link").json()["path"]
    assert client.post(f"/jobs/{j}/referral-link").json()["path"] == link  # same link each time
    ref = link.split("ref=")[1]
    assert client.get(job_path(link), params={"ref": ref}).json()["referred"] is True
    assert client.get(job_path(link), params={"ref": "nope"}).json()["referred"] is False
    assert post(client, link, {**ASHA, "ref": ref}).status_code == 202
    e = entries(client, j)[0]
    assert e["source"] == "referral"
    apps = client.get(f"/candidates/{e['candidate']['id']}/applications").json()
    assert apps[0]["referrer_name"] == "Test User"


def test_spam_checks(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    ws = setup(client, PERMS)
    j = public_job(client, ws)
    path = client.get(f"/jobs/{j}/posting").json()["path"]
    # A bot fills the hidden field: it sees the usual thank-you, nothing is stored.
    assert post(client, path, {**ASHA, "website": "http://spam.example"}).status_code == 202
    assert entries(client, j) == []
    # With Turnstile keys, a form without a passed challenge is refused.
    monkeypatch.setattr(settings, "turnstile_secret_key", "test-secret")
    assert post(client, path, ASHA).json()["detail"] == "bot_check"
    monkeypatch.setattr(settings, "turnstile_secret_key", None)
    # One email, many tries: five a day, the refused one included.
    codes = [post(client, path, ASHA).status_code for _ in range(5)]
    assert codes == [202] * 4 + [409]


def test_blocked_and_deleted(client: TestClient) -> None:
    ws = setup(client, PERMS)
    j = public_job(client, ws)
    path = client.get(f"/jobs/{j}/posting").json()["path"]
    assert post(client, path, ASHA).status_code == 202
    cid = entries(client, j)[0]["candidate"]["id"]
    assert client.get(f"/candidates/{cid}/export").json()["applications"][0]["consent_version"]
    assert client.delete(f"/candidates/{cid}").status_code == 204
    with tenant_session(ws["tenant"]) as s:
        assert s.execute(text("SELECT count(*) FROM careers.applications")).scalar() == 0
    # They asked to be removed: applying again stores nothing, and they aren't told why.
    assert post(client, path, ASHA).status_code == 202
    assert entries(client, j) == []


def test_isolation_and_permissions(client: TestClient) -> None:
    a = setup(client, PERMS)
    j = public_job(client, a)
    path = client.get(f"/jobs/{j}/posting").json()["path"]
    assert post(client, path, ASHA).status_code == 202
    cid = entries(client, j)[0]["candidate"]["id"]

    b = setup(client, PERMS)
    assert client.get(f"/jobs/{j}/posting").status_code == 404
    assert client.put(f"/jobs/{j}/posting", json={"is_public": False}).status_code == 404
    assert client.post(f"/jobs/{j}/referral-link").status_code == 404
    assert client.get(f"/candidates/{cid}/applications").json() == []
    # B's address doesn't show A's jobs.
    client.put("/settings/careers", json=NOTICE)
    assert client.get(f"/public/careers/{slug_of(b)}").json()["jobs"] == []
    assert client.get(f"/public/careers/{slug_of(b)}/jobs/{path.split('/')[-1]}").status_code \
        == 404

    # Without careers.manage the page settings are out of reach; a viewer can still refer.
    viewer = add_member(a["tenant"])
    set_role(a["tenant"], viewer, "tenant", ["candidates.view"])
    sign_in(client, viewer)
    assert client.get("/settings/careers").status_code == 403
    assert client.put(f"/jobs/{j}/posting", json={"is_public": False}).status_code == 403
    assert client.post(f"/jobs/{j}/referral-link").status_code == 200
