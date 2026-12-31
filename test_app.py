from fastapi.testclient import TestClient
from app import app

client = TestClient(app)


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_analyze_risky_contract():
    r = client.post("/api/analyze", json={
        "title": "Sample SaaS ToS",
        "text": "This agreement will automatically renew each year. We may modify these terms at any time at our sole discretion. All payments are non-refundable and subject to an early termination fee."
    })
    assert r.status_code == 201
    data = r.json()
    assert data["risk_level"] == "HIGH"
    assert data["risk_score"] >= 50
    assert len(data["findings"]) >= 3
