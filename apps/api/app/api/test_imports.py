"""Excel / CSV import, duplicate rules and candidate change history. Synthetic data only."""

import hashlib
import io
from collections.abc import Iterator
from typing import Any

import httpx
import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.api.test_auth import browser
from app.api.test_candidates import ALL, ASHA, add, job
from app.api.test_events import event
from app.api.test_jobs import setup
from app.api.test_jobs import taxonomy as taxonomy  # noqa: F401 (fixture)
from app.api.test_org import MUMBAI, sign_in
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.core import files
from app.modules.intake import imports

EVERYTHING = (*ALL, "events.edit", "users.manage")
HEADERS = ["Candidate Name", "Email ID", "Mobile", "Designation", "Company", "City",
           "Total Experience", "LinkedIn URL", "Remarks"]


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def xlsx(rows: list[list[Any]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    for r in rows:
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def start(client: TestClient, data: bytes, mime: str = files.XLSX, name: str = "people.xlsx",
          **target: Any) -> Any:
    """Start an import, PUT the bytes to storage like the browser, confirm. Returns the import."""
    r = client.post("/imports", json={**target, "file": {
        "filename": name, "mime_type": mime, "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest()}})
    assert r.status_code == 201, r.text
    started = r.json()
    assert httpx.put(started["upload_url"], content=data,
                     headers={"Content-Type": mime}).status_code == 200
    up = client.post(f"/imports/{started['import_id']}/uploaded")
    assert up.status_code == 200, up.text
    return client.get(f"/imports/{started['import_id']}").json()


def test_import_into_a_job(client: TestClient) -> None:
    ws = setup(client, EVERYTHING)
    j = job(client, ws)
    existing = add(client, j, candidate=ASHA).json()["candidate_id"]
    data = xlsx([HEADERS,
                 ["Ravi Kumar", "ravi.kumar.test@example.com", 919845011223, "Data Analyst",
                  "Globex", "Mumbai", "5 years", "linkedin.com/in/ravi-kumar-test", "Referred"],
                 ["Meena Shah", "", "", "Engineer", "", "", "", "", ""],
                 [None] * 9,  # an empty row is skipped
                 ["", "nobody.test@example.com", "", "", "", "", "", "", ""],
                 ["Bad Email", "not-an-email", "", "", "", "", "", "", ""],
                 ["Asha R.", "asha.rao@example.com", "", "Lead Data Engineer", "Initech",
                  "Mumbai", "6", "", ""]])
    imp = start(client, data, target="job", job_id=j)
    assert imp["status"] == "mapping" and imp["headers"] == HEADERS
    assert imp["mapping"] == ["full_name", "email", "phone", "current_title", "current_company",
                              "location", "experience_years", "linkedin", "note"]
    assert imp["samples"][0][0] == "Ravi Kumar" and imp["samples"][0][2] == "919845011223"

    bad = client.put(f"/imports/{imp['id']}/mapping", json={"mapping": [None] * 9})
    assert bad.status_code == 409 and bad.json()["detail"] == "name_column_required"
    ready = client.put(f"/imports/{imp['id']}/mapping", json={"mapping": imp["mapping"]})
    assert ready.status_code == 200
    imp = client.get(f"/imports/{imp['id']}").json()
    assert (imp["status"], imp["total"], imp["valid"]) == ("ready", 5, 3)
    assert [(e["row"], e["field"], e["code"]) for e in imp["row_errors"]] == [
        (5, "full_name", "required"), (6, "email", "invalid")]

    done = client.post(f"/imports/{imp['id']}/run")
    assert done.status_code == 200
    imp = client.get(f"/imports/{imp['id']}").json()
    assert (imp["status"], imp["added"], imp["duplicates"], imp["failed"],
            imp["pending_duplicates"]) == ("done", 2, 1, 2, 1)
    entries = client.get(f"/jobs/{j}/candidates").json()
    by_name = {e["candidate"]["full_name"]: e for e in entries}
    assert set(by_name) == {"Asha Rao", "Ravi Kumar", "Meena Shah"}
    assert by_name["Ravi Kumar"]["source"] == "excel"
    ravi = client.get(f"/candidates/{by_name['Ravi Kumar']['candidate_id']}").json()
    assert ravi["origin"] == "excel" and ravi["location"]["name"] == "Mumbai"
    assert ravi["total_experience_months"] == 60 and ravi["notes"][0]["body"] == "Referred"
    # A number typed without "+" is still read as an Indian mobile.
    assert {(c["kind"], c["value"]) for c in ravi["contacts"]} == {
        ("email", "ravi.kumar.test@example.com"), ("phone", "+919845011223")}

    # Failed rows come back as a sheet with an Error column.
    link = client.get(f"/imports/{imp['id']}/failed-rows").json()["url"]
    sheet = openpyxl.load_workbook(io.BytesIO(httpx.get(link).content)).active
    assert sheet is not None
    got = [list(r) for r in sheet.iter_rows(values_only=True)]
    assert got[0] == [*HEADERS, "Error"] and len(got) == 3
    assert got[1][-1] == "full_name: missing" and got[2][-1] == "email: not valid"

    # The duplicate waits: both sets of details side by side.
    dup = client.get(f"/imports/{imp['id']}/duplicates").json()
    assert len(dup) == 1 and dup[0]["reason"] == "email" and dup[0]["row"] == 7
    assert dup[0]["candidate_id"] == existing
    assert dup[0]["sheet"]["current_title"] == "Lead Data Engineer"
    assert dup[0]["existing"]["current_title"] == "Data Engineer"
    assert dup[0]["existing"]["email"] == "asha.rao@example.com"

    # Approve: the sheet's values replace the old ones, each change is kept.
    ok = client.post(f"/imports/{imp['id']}/duplicates/approve", json={"ids": [dup[0]["id"]]})
    assert ok.json() == {"count": 1}
    asha = client.get(f"/candidates/{existing}").json()
    assert (asha["full_name"], asha["current_title"], asha["current_company"]) == (
        "Asha R.", "Lead Data Engineer", "Initech")
    changes = {c["field"]: (c["old_value"], c["new_value"]) for c in asha["changes"]}
    assert changes["current_title"] == ("Data Engineer", "Lead Data Engineer")
    assert changes["full_name"] == ("Asha Rao", "Asha R.")
    assert changes["experience"] == ("54", "72")
    assert "email" not in changes  # same email: nothing to replace
    assert client.get(f"/imports/{imp['id']}").json()["pending_duplicates"] == 0

    # Undo takes it all back.
    assert client.post(f"/imports/{imp['id']}/duplicates/undo",
                       json={"all": True}).json() == {"count": 1}
    asha = client.get(f"/candidates/{existing}").json()
    assert (asha["full_name"], asha["current_title"]) == ("Asha Rao", "Data Engineer")
    assert all(c["reverted"] for c in asha["changes"])
    assert client.post(f"/imports/{imp['id']}/duplicates/skip",
                       json={"all": True}).json() == {"count": 1}

    # The same headers next time: the saved mapping comes back.
    mine = [*imp["mapping"][:-1], None]
    again = start(client, data, target="job", job_id=j)
    client.put(f"/imports/{again['id']}/mapping", json={"mapping": mine})
    third = start(client, data, target="job", job_id=j)
    assert third["mapping"] == mine
    listed = client.get("/imports", params={"job_id": j}).json()
    assert [x["id"] for x in listed][:1] == [third["id"]]


def test_event_import_with_a_job_column(client: TestClient) -> None:
    ws = setup(client, EVERYTHING)
    e = client.post("/events", json=event(ws)).json()
    analyst, engineer = job(client, ws, title="Analyst"), job(client, ws, title="Engineer")
    for j in (analyst, engineer):
        client.post(f"/events/{e['id']}/jobs", json={"job_id": j})
    csv_data = (b"Name;Email;Job\n"
                b"Lata Iyer;lata.iyer.test@example.com;analyst\n"
                b"Om Prakash;om.prakash.test@example.com;Engineer\n"
                b"Nina Das;nina.das.test@example.com;Designer\n")
    imp = start(client, csv_data, "application/vnd.ms-excel", "drive.csv", target="event",
                event_id=e["id"])
    assert imp["mapping"] == ["full_name", "email", "job"]
    no_job = client.put(f"/imports/{imp['id']}/mapping",
                        json={"mapping": ["full_name", "email", None]})
    assert no_job.json()["detail"] == "job_column_required"
    client.put(f"/imports/{imp['id']}/mapping", json={"mapping": imp["mapping"]})
    imp = client.get(f"/imports/{imp['id']}").json()
    assert imp["valid"] == 2 and imp["row_errors"] == [
        {"row": 4, "field": "job", "code": "unknown_job"}]
    client.post(f"/imports/{imp['id']}/run")
    assert [c["candidate"]["full_name"] for c in
            client.get(f"/jobs/{analyst}/candidates").json()] == ["Lata Iyer"]
    assert [c["candidate"]["full_name"] for c in
            client.get(f"/jobs/{engineer}/candidates").json()] == ["Om Prakash"]
    assert [x["id"] for x in client.get("/imports", params={"event_id": e["id"]}).json()] == [
        imp["id"]]

    # Or one of the event's jobs for every row: then the Job column isn't used.
    one = start(client, csv_data, "text/csv", "drive.csv", target="event", event_id=e["id"],
                job_id=engineer)
    assert one["mapping"] == ["full_name", "email", None]
    other = job(client, ws, title="Not in the event")
    stray = client.post("/imports", json={"target": "event", "event_id": e["id"],
                                          "job_id": other, "file": {
        "filename": "x.csv", "mime_type": "text/csv", "size_bytes": 3, "sha256": "0" * 64}})
    assert stray.status_code == 404


def test_bank_import_and_file_checks(client: TestClient) -> None:
    setup(client, EVERYTHING)
    data = xlsx([["First name", "Last name", "Phone"], ["Uma", "Pillai", "098450 22334"]])
    imp = start(client, data, target="bank")
    assert imp["mapping"] == ["first_name", "last_name", "phone"]
    client.put(f"/imports/{imp['id']}/mapping", json={"mapping": imp["mapping"]})
    client.post(f"/imports/{imp['id']}/run")
    imp = client.get(f"/imports/{imp['id']}").json()
    assert (imp["added"], imp["has_error_file"]) == (1, False)
    assert [x["id"] for x in client.get("/imports").json()] == [imp["id"]]

    old_xls = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600
    bad = start(client, old_xls, "application/vnd.ms-excel", "old.xls", target="bank")
    assert (bad["status"], bad["error"]) == ("failed", "unsupported_type")
    assert start(client, b"Name\n", "text/csv", target="bank")["error"] == "empty"
    r = client.post("/imports", json={"target": "bank", "file": {
        "filename": "a.pdf", "mime_type": "application/pdf", "size_bytes": 10,
        "sha256": "0" * 64}})
    assert r.json()["detail"] == "unsupported_type"


def test_duplicate_rules(client: TestClient) -> None:
    ws = setup(client, EVERYTHING)
    j = job(client, ws)
    assert client.get("/settings/duplicates").json()["rules"] == [
        ["email"], ["phone"], ["link"], ["name", "company"], ["name", "location"]]
    add(client, j, candidate=ASHA)
    # The same mobile written the local way is the same number.
    local = {"full_name": "Someone Else", "phone": "098765 43210"}
    assert client.post("/candidates/duplicates", json=local).json()[0]["reason"] == "phone"

    # A workspace that only trusts email: same phone is no longer a duplicate.
    r = client.put("/settings/duplicates", json={"rules": [["email"], ["name"]]})
    assert r.json()["rules"] == [["email"], ["name"]]
    assert client.post("/candidates/duplicates", json=local).json() == []
    near = {"full_name": "Asha Rao", "current_company": "Elsewhere"}
    assert client.post("/candidates/duplicates", json=near).json()[0]["reason"] == "name"
    nonsense = client.put("/settings/duplicates", json={"rules": [["company"]]})
    assert nonsense.status_code == 422

    sign_in(client, setup(client, ALL)["user"])  # no users.manage
    assert client.put("/settings/duplicates", json={"rules": [["email"]]}).status_code == 403


def test_other_workspaces_get_404(client: TestClient) -> None:
    ws = setup(client, EVERYTHING)
    j = job(client, ws)
    add(client, j, candidate=ASHA)
    data = xlsx([["Name", "Email"], ["Asha Rao", "asha.rao@example.com"], ["Pia", "x"]])
    imp = start(client, data, target="job", job_id=j)
    client.put(f"/imports/{imp['id']}/mapping", json={"mapping": imp["mapping"]})
    client.post(f"/imports/{imp['id']}/run")
    dup = client.get(f"/imports/{imp['id']}/duplicates").json()[0]

    setup(client, EVERYTHING)  # another workspace, signed in
    i = imp["id"]
    for method, url, body in [
        ("get", f"/imports/{i}", None), ("get", f"/imports/{i}/duplicates", None),
        ("get", f"/imports/{i}/failed-rows", None), ("post", f"/imports/{i}/uploaded", None),
        ("put", f"/imports/{i}/mapping", {"mapping": ["full_name", None]}),
        ("post", f"/imports/{i}/run", None),
        ("post", f"/imports/{i}/duplicates/approve", {"ids": [dup["id"]]}),
        ("post", f"/imports/{i}/duplicates/undo", {"all": True}),
    ]:
        r = client.request(method, url, json=body)
        assert r.status_code == 404, (url, r.status_code)
    stranger = client.post("/imports", json={"target": "job", "job_id": j, "file": {
        "filename": "x.csv", "mime_type": "text/csv", "size_bytes": 3, "sha256": "0" * 64}})
    assert stranger.status_code == 404


def test_reading_and_suggesting() -> None:
    rows = list(imports.read_rows(xlsx([["Name", "Phone"], ["Rafi", 9845011223.0]])))
    assert rows == [["Name", "Phone"], ["Rafi", "9845011223"]]
    assert list(imports.read_rows("Name,City\nZoya,Pune\n".encode("cp1252"))) == [
        ["Name", "City"], ["Zoya", "Pune"]]
    assert imports.suggest(["E-mail Address", "Mobile No.", "Emial", "Job", "Name", "name"],
                           for_event=False) == ["email", "phone", None, None, "full_name", None]
    assert imports.suggest(["Job"], for_event=True) == ["job"]
    cand, errs = imports.to_candidate({"full_name": "Kiran", "experience_years": "12.5 yrs",
                                       "email": "a.test@example.com; b.test@example.com"})
    assert errs == [] and cand is not None
    assert (cand.experience_years, cand.email) == (12.5, "a.test@example.com")
    assert imports.to_candidate({"full_name": "Old", "experience_years": "90"})[1] == [
        ("experience_years", "invalid")]
    assert MUMBAI  # places fixture loaded for location lookups
