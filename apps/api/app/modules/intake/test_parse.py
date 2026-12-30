"""Rule-based resume parsing. Synthetic text only."""

from datetime import date

from app.modules.bank.schemas import ExperienceRow
from app.modules.intake import parse
from app.modules.intake.resumes import _months

BODY = """RAVI KUMAR
Senior Data Engineer | Pune
ravi.kumar.test@example.com · 098765 43210 · https://github.com/ravi-test
Northwind — Senior Data Engineer, 2021 – Present. Ravi led a team of four.
"""


def test_rules_find_contacts_and_the_name() -> None:
    r = parse.rules(BODY, "in")
    assert (r.name, r.name_sure) == ("Ravi Kumar", True)
    assert r.emails == ["ravi.kumar.test@example.com"]
    assert r.phones == ["+919876543210"]
    assert r.links == ["https://github.com/ravi-test"]
    assert parse.rules("Curriculum Vitae\nRavi Kumar\n", "in").name_sure is False


def test_redact_removes_everything_personal() -> None:
    out = parse.redact(BODY, parse.rules(BODY, "in"), "in")
    for gone in ("Ravi", "RAVI", "Kumar", "ravi.kumar", "98765", "github"):
        assert gone not in out
    assert "Northwind" in out and "[name] led a team" in out


def test_file_type_comes_from_the_bytes() -> None:
    assert parse.kind_of(b"%PDF-1.7 ...") == "pdf"
    assert parse.kind_of(b"\x89PNG\r\n") == "image"
    assert parse.kind_of(b"PK\x03\x04 not really a zip") is None
    assert parse.kind_of(b"<html>") is None


def test_grounding_and_months() -> None:
    assert parse.grounded("northwind", BODY) and not parse.grounded("Contoso", BODY)
    assert not parse.grounded(None, BODY)

    def job(a: date, b: date | None) -> ExperienceRow:
        return ExperienceRow(company_name="x", title="y", start_date=a, end_date=b,
                             is_current=b is None)
    # Overlapping jobs count once: Jan 2020–Jan 2022 plus Jan 2021–Jan 2023 = 36 months.
    assert _months([job(date(2020, 1, 1), date(2022, 1, 1)),
                    job(date(2021, 1, 1), date(2023, 1, 1))]) == 36
    assert _months([]) is None
