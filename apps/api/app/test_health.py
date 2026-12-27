from fastapi.testclient import TestClient

from app.main import app


def test_health_reports_database_up() -> None:
    res = TestClient(app).get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "database": "ok"}
