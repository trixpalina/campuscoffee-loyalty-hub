from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

def test_cafes_have_menu():
    response = client.get("/api/cafes")
    assert response.status_code == 200
    cafes = response.json()
    assert len(cafes) >= 1
    assert len(cafes[0]["drinks"]) >= 1
