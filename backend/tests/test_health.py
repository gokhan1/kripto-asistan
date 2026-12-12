from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_reports_paper_only_mode() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "trading_mode": "paper",
        "live_trading_available": False,
    }
