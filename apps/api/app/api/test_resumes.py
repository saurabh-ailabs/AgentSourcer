"""Resume upload: storage, parsing, the LLM gateway, review, keys, caps and isolation.
Synthetic data only; the LLM is faked (no real AI calls in tests)."""

import hashlib
import io
import json
import sys
from collections.abc import Iterator
from typing import Any

import docx
import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.test_auth import browser
from app.api.test_candidates import ALL, job
from app.api.test_jobs import setup
from app.api.test_jobs import taxonomy as taxonomy  # noqa: F401 (fixture)
from app.api.test_org import add_member, sign_in
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.api.test_processes import set_role
from app.core.config import settings
from app.core.tenant import tenant_session
from app.modules.llm import service as llm

ADMIN_AI = (*ALL, "integrations.manage")
LINES = ["Kavya Menon", "Data Engineer · Mumbai, India",
         "kavya.menon.test@example.com | +91 98200 11122 | linkedin.com/in/kavya-menon-test",
         "Experience", "Acme Analytics — Data Engineer, Jan 2021 – Present",
         "Built SQL pipelines for 40 dashboards. Kavya mentored two analysts.",
         "Education", "Pune Institute of Data — BSc Statistics, 2016 – 2019"]
STRUCTURE = {
    "headline": "Data Engineer", "current_title": "Data Engineer",
    "current_company": "Acme Analytics", "location": "Mumbai, India",
    "experiences": [{"company": "Acme Analytics", "title": "Data Engineer", "start": "2021-01",
                     "end": None, "is_current": True}],
    "educations": [{"institution": "Pune Institute of Data", "degree": "BSc",
                    "field": "Statistics", "start_year": 2016, "end_year": 2019}],
    "skills": [{"label": "SQL", "evidence": "Built SQL pipelines for 40 dashboards"},
               {"label": "Quantum Basketry", "evidence": None}],
}


ANSWER = [STRUCTURE]  # what the fake LLM says; a test may swap it


def docx_bytes(lines: list[str]) -> bytes:
    d = docx.Document()
    for line in lines:
        d.add_paragraph(line)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def pdf_bytes(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    for i, line in enumerate(lines):
        page.insert_text((50, 60 + 18 * i), line.replace("—", "-").replace("–", "-")
                         .replace("·", "-"))
    return bytes(doc.tobytes())


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


@pytest.fixture
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    """Records every provider call (key and text sent) and answers with STRUCTURE."""
    calls: list[dict[str, str]] = []

    def call(t: llm.Task, c: llm.Choice, user_text: str) -> tuple[str, dict[str, int], float]:
        calls.append({"key": c.key or "", "text": user_text, "provider": c.provider,
                      "model": c.model or t.model, "base_url": c.base_url or ""})
        return json.dumps(ANSWER[0]), {"input": 900, "output": 300, "cached": 0}, 0.0006

    monkeypatch.setattr(llm, "_call", call)
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-platform-test")
    return calls


def upload(client: TestClient, job_id: str, data: bytes, mime: str, name: str = "cv.docx",
           put: bool = True) -> Any:
    """Start an upload, PUT the bytes to storage like the browser, confirm. Returns the parse."""
    r = client.post(f"/jobs/{job_id}/resume-uploads", json={"files": [{
        "filename": name, "mime_type": mime, "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest()}]})
    assert r.status_code == 201, r.text
    u = r.json()[0]
    if put:
        assert httpx.put(u["upload_url"], content=data,
                         headers={"Content-Type": mime}).status_code == 200
    return client.post(f"/resume-parses/{u['parse_id']}/uploaded")


DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def test_a_clear_resume_becomes_a_candidate(client: TestClient,
                                            fake_llm: list[dict[str, str]]) -> None:
    ws = setup(client, ALL)
    j = job(client, ws)
    data = docx_bytes(LINES)
    p = upload(client, j, data, DOCX)
    assert p.status_code == 200 and p.json()["status"] == "queued"

    entries = client.get(f"/jobs/{j}/candidates").json()
    assert [(e["candidate"]["full_name"], e["source"]) for e in entries] == [
        ("Kavya Menon", "resume")]
    assert client.get(f"/jobs/{j}/resume-parses").json() == []  # nothing left to review
    c = client.get(f"/candidates/{entries[0]['candidate_id']}").json()
    assert c["origin"] == "resume" and c["current_company"] == "Acme Analytics"
    assert c["location"]["name"] == "Mumbai"
    assert {(x["kind"], x["value"]) for x in c["contacts"]} == {
        ("email", "kavya.menon.test@example.com"), ("phone", "+919820011122")}
    h = c["history"]
    # The skill the resume doesn't mention is dropped: only what it says is kept (§7.4).
    assert [e["company_name"] for e in h["experiences"]] == ["Acme Analytics"]
    assert [(k["label"], k["evidence"]) for k in h["skills"]] == [
        ("SQL", "Built SQL pipelines for 40 dashboards")]
    assert h["educations"][0]["institution"] == "Pune Institute of Data"

    # The LLM never saw the name or contacts; the call log holds no text at all.
    sent = fake_llm[0]["text"]
    assert all(x not in sent for x in ("Kavya", "Menon", "kavya.menon", "98200", "linkedin"))
    assert "<resume>" in sent and fake_llm[0]["key"] == "sk-ant-platform-test"
    with tenant_session(ws["tenant"]) as s:
        log = s.execute(text("SELECT key_source, input_tokens, valid FROM llm.llm_calls")).all()
        assert [tuple(r) for r in log] == [("platform", 900, True)]
        assert s.execute(text("SELECT used FROM identity.usage_counters"
                              " WHERE metric = 'llm_tokens'")).scalar() == 1200
        parked = s.execute(text("SELECT contacts_encrypted FROM intake.resume_parses")).scalar()
        assert parked is None  # cleared once the candidate exists

    # The stored resume downloads through a signed link.
    resume = c["resumes"][0]
    link = client.get(f"/candidates/{c['id']}/resumes/{resume['file_id']}").json()["url"]
    assert httpx.get(link).content == data

    # Same resume again, to another job: the cache answers, and the duplicate waits for review.
    j2 = job(client, ws, title="Analytics Engineer")
    again = upload(client, j2, docx_bytes(LINES), DOCX).json()
    assert len(fake_llm) == 1
    review = client.get(f"/resume-parses/{again['id']}").json()
    assert review["status"] == "needs_review" and review["low"] == []
    assert [d["reason"] for d in review["duplicates"]] == ["email"]
    assert review["draft"]["email"] == "kavya.menon.test@example.com"
    blocked = client.post(f"/resume-parses/{again['id']}/confirm", json={"candidate": {
        "full_name": "Kavya Menon", "email": "kavya.menon.test@example.com"}})
    assert blocked.json()["detail"] == "duplicate"
    ok = client.post(f"/resume-parses/{again['id']}/confirm",
                     json={"existing_id": c["id"], "note": "Second resume."})
    assert ok.status_code == 201 and ok.json()["candidate_id"] == c["id"]
    assert [r["version"] for r in client.get(f"/candidates/{c['id']}").json()["resumes"]] == [
        2, 1]


def test_an_invented_job_waits_for_a_person(client: TestClient, fake_llm: list[dict[str, str]],
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    invented = {"company": "Invented Corp", "title": "Wizard", "start": "2019-01", "end": None,
                "is_current": False}
    monkeypatch.setattr(sys.modules[__name__], "ANSWER", [{
        **STRUCTURE, "experiences": [*STRUCTURE["experiences"], invented],
        "current_company": "Invented Corp"}])
    ws = setup(client, ALL)
    j = job(client, ws)
    p = upload(client, j, docx_bytes(LINES), DOCX).json()
    review = client.get(f"/resume-parses/{p['id']}").json()
    assert review["status"] == "needs_review"
    assert set(review["low"]) == {"history", "current_company"}
    assert "inline" in review["file_url"]  # opens in the browser, to check against
    assert review["draft"]["current_company"] is None
    assert [e["company_name"] for e in review["history"]["experiences"]] == ["Acme Analytics"]
    assert client.get(f"/jobs/{j}/candidates").json() == []


def test_without_a_key_the_recruiter_fills_in_the_rest(client: TestClient) -> None:
    ws = setup(client, ALL)
    j = job(client, ws)
    p = upload(client, j, pdf_bytes(LINES), "application/pdf", "cv.pdf").json()
    review = client.get(f"/resume-parses/{p['id']}").json()
    assert review["status"] == "needs_review" and review["error"] == "no_key"
    assert "ai" in review["low"] and review["draft"]["full_name"] == "Kavya Menon"
    assert review["draft"]["phone"] == "+919820011122"
    assert [x["id"] for x in client.get(f"/jobs/{j}/resume-parses").json()] == [p["id"]]
    done = client.post(f"/resume-parses/{p['id']}/confirm", json={"candidate": {
        "full_name": "Kavya Menon", "email": "kavya.menon.test@example.com",
        "current_title": "Data Engineer"}})
    assert done.status_code == 201 and done.json()["source"] == "resume"
    again = client.post(f"/resume-parses/{p['id']}/confirm", json={"existing_id": done.json()[
        "candidate_id"]})
    assert again.json()["detail"] == "not_reviewable"


def test_uploads_are_checked(client: TestClient, fake_llm: list[dict[str, str]]) -> None:
    ws = setup(client, ALL)
    j = job(client, ws)

    def start(**f: Any) -> Any:
        body = {"filename": "a.pdf", "mime_type": "application/pdf", "size_bytes": 10,
                "sha256": "0" * 64, **f}
        return client.post(f"/jobs/{j}/resume-uploads", json={"files": [body]})

    assert start(mime_type="text/html").json()["detail"] == "unsupported_type"
    assert start(size_bytes=11 * 1024 * 1024).json()["detail"] == "too_large"
    assert upload(client, j, b"%PDF-1.4", "application/pdf", put=False).json()[
        "detail"] == "upload_missing"
    fake = upload(client, j, b"MZ not a resume at all", "application/pdf", "x.pdf").json()
    assert client.get(f"/resume-parses/{fake['id']}").json()["error"] == "unsupported_type"
    # A failed upload can be hidden from the job, and put back (undo).
    assert client.delete(f"/resume-parses/{fake['id']}").status_code == 204
    assert all(x["id"] != fake["id"] for x in client.get(f"/jobs/{j}/resume-parses").json())
    assert client.post(f"/resume-parses/{fake['id']}/restore").status_code == 204
    assert any(x["id"] == fake["id"] for x in client.get(f"/jobs/{j}/resume-parses").json())
    assert fake_llm == []


def test_a_workspace_can_use_its_own_key(client: TestClient, fake_llm: list[dict[str, str]],
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    ws = setup(client, ADMIN_AI)
    status = client.get("/settings/ai").json()
    assert status["own_key"] is False and status["provider"] == "anthropic"
    assert status["platform_key"] is True and status["last4"] is None
    assert client.post("/settings/ai/key/reveal").status_code == 404
    monkeypatch.setattr(llm, "_check_key", lambda p, k, b: bool(k and k.endswith("good")))
    bad = client.put("/settings/ai/key", json={"api_key": "sk-ant-api03-wrongwrongwrong"})
    assert bad.json()["detail"] == "invalid_key"
    key = "sk-ant-api03-test-key-good"
    saved = client.put("/settings/ai/key", json={"api_key": key}).json()
    assert saved["own_key"] and saved["last4"] == "good" and saved["updated_by_name"]
    shown = client.post("/settings/ai/key/reveal")
    assert shown.json() == {"api_key": key} and shown.headers["cache-control"] == "no-store"
    with tenant_session(ws["tenant"]) as s:
        blob = s.execute(text("SELECT key_encrypted FROM llm.provider_keys")).scalar_one()
        assert key.encode() not in bytes(blob)
        assert s.execute(text("SELECT count(*) FROM identity.audit_log"
                              " WHERE action = 'llm_key.revealed'")).scalar() == 1

    j = job(client, ws)
    upload(client, j, docx_bytes(LINES), DOCX)
    assert fake_llm[0]["key"] == key  # the workspace's key, not the platform's
    with tenant_session(ws["tenant"]) as s:
        assert s.execute(text("SELECT key_source FROM llm.llm_calls")).scalar() == "tenant"
        assert s.execute(text("SELECT count(*) FROM identity.usage_counters")).scalar() == 0
    assert client.delete("/settings/ai/key").json()["own_key"] is False

    member = add_member(ws["tenant"])
    set_role(ws["tenant"], member, "tenant", ["candidates.view"])
    sign_in(client, member)
    assert client.get("/settings/ai").status_code == 403
    assert client.put("/settings/ai/key", json={"api_key": key}).status_code == 403
    assert client.post("/settings/ai/key/reveal").status_code == 403


def test_a_workspace_can_pick_another_provider(client: TestClient, fake_llm: list[dict[str, str]],
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    ws = setup(client, ADMIN_AI)
    checked: list[tuple[str, str | None, str | None]] = []

    def check(p: str, k: str | None, b: str | None) -> bool:
        checked.append((p, k, b))
        return True

    monkeypatch.setattr(llm, "_check_key", check)
    put = lambda body: client.put("/settings/ai/key", json=body)  # noqa: E731

    assert put({"provider": "openai", "api_key": "sk-proj-test-key-1234"}).status_code == 422
    saved = put({"provider": "openai", "api_key": "sk-proj-test-key-1234", "model": "gpt-test"})
    assert saved.json()["provider"] == "openai" and saved.json()["model"] == "gpt-test"
    upload(client, job(client, ws), docx_bytes(LINES), DOCX)
    assert fake_llm[-1]["provider"] == "openai" and fake_llm[-1]["model"] == "gpt-test"
    assert fake_llm[-1]["key"] == "sk-proj-test-key-1234"
    with tenant_session(ws["tenant"]) as s:
        row = s.execute(text("SELECT provider, model, key_source FROM llm.llm_calls")).one()
        assert tuple(row) == ("openai", "gpt-test", "tenant")

    # Change only the model: the saved key is kept.
    assert put({"provider": "openai", "model": "gpt-test-2"}).json()["last4"] == "1234"
    assert checked[-1] == ("openai", "sk-proj-test-key-1234", None)
    # Another provider needs its own key; the old one isn't sent to it.
    assert put({"provider": "deepseek", "model": "deepseek-chat"}).json()["detail"] == \
        "key_required"

    # A self-hosted server: address required, key optional, private addresses refused in
    # production.
    server = {"provider": "openai_compatible", "model": "llama3.1"}
    assert put(server).status_code == 422
    monkeypatch.setattr(settings, "llm_allow_private_urls", False)
    local = put({**server, "base_url": "http://127.0.0.1:11434/v1"})
    assert local.json()["detail"] == "private_url"
    monkeypatch.setattr(settings, "llm_allow_private_urls", True)
    ok = put({**server, "base_url": "http://127.0.0.1:11434/v1/"}).json()
    assert ok["base_url"] == "http://127.0.0.1:11434/v1" and ok["has_key"] is False
    assert client.post("/settings/ai/key/reveal").status_code == 404
    with tenant_session(ws["tenant"]) as s:
        assert s.execute(text("SELECT count(*) FROM llm.provider_keys")).scalar() == 1


def test_the_daily_cap_stops_platform_calls(client: TestClient, fake_llm: list[dict[str, str]],
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "llm_daily_tokens", 0)
    ws = setup(client, ALL)
    p = upload(client, job(client, ws), docx_bytes(LINES), DOCX).json()
    assert client.get(f"/resume-parses/{p['id']}").json()["error"] == "budget"
    assert fake_llm == []


def test_other_workspaces_cannot_reach_uploads(client: TestClient,
                                               fake_llm: list[dict[str, str]]) -> None:
    a = setup(client, ALL)
    ja = job(client, a)
    upload(client, ja, docx_bytes(LINES), DOCX)
    cand = client.get(f"/jobs/{ja}/candidates").json()[0]["candidate_id"]
    resume = client.get(f"/candidates/{cand}").json()["resumes"][0]["file_id"]
    pa = upload(client, ja, pdf_bytes(["Nobody Here", "no contact"] + LINES[3:]),
                "application/pdf", "a.pdf").json()

    b = setup(client, ADMIN_AI)
    assert b["tenant"] != a["tenant"]
    assert client.get(f"/resume-parses/{pa['id']}").status_code == 404
    assert client.post(f"/resume-parses/{pa['id']}/uploaded").status_code == 404
    assert client.post(f"/resume-parses/{pa['id']}/confirm",
                       json={"candidate": {"full_name": "X"}}).status_code == 404
    assert client.delete(f"/resume-parses/{pa['id']}").status_code == 404
    assert client.get(f"/jobs/{ja}/resume-parses").status_code == 404
    assert client.post(f"/jobs/{ja}/resume-uploads", json={"files": [{
        "filename": "a.pdf", "mime_type": "application/pdf", "size_bytes": 5,
        "sha256": "0" * 64}]}).status_code == 404
    assert client.get(f"/candidates/{cand}/resumes/{resume}").status_code == 404
