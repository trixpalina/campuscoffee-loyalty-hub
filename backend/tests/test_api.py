import pytest
from fastapi.testclient import TestClient
from app.main import app

@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client

def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

def test_cafes_have_menu(client):
    response = client.get("/api/cafes")
    assert response.status_code == 200
    cafes = response.json()
    assert len(cafes) >= 1
    assert len(cafes[0]["drinks"]) >= 1


def test_registration_login_and_current_user():
    import uuid
    email = f"test-{uuid.uuid4().hex[:10]}@example.com"
    with TestClient(app) as test_client:
        registered = test_client.post("/api/auth/register", json={
            "name": "Тестовый студент",
            "email": email,
            "password": "strong-pass-123"
        })
        assert registered.status_code == 201
        token = registered.json()["access_token"]
        assert token
        me = test_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["email"] == email
        logged_in = test_client.post("/api/auth/login", json={
            "email": email,
            "password": "strong-pass-123"
        })
        assert logged_in.status_code == 200
        assert logged_in.json()["access_token"]

def test_orders_require_authentication(client):
    response = client.post("/api/orders", json={
        "customer_name": "Студент",
        "customer_email": "student@example.com",
        "drink_id": 1
    })
    assert response.status_code == 401

def test_customer_cannot_access_barista_queue():
    import uuid
    email = f"customer-{uuid.uuid4().hex[:10]}@example.com"
    with TestClient(app) as test_client:
        registered = test_client.post("/api/auth/register", json={
            "name": "Обычный клиент",
            "email": email,
            "password": "strong-pass-123"
        })
        token = registered.json()["access_token"]
        response = test_client.get("/api/barista/orders", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 403

def test_customer_cannot_access_owner_analytics():
    import uuid
    email = f"customer-{uuid.uuid4().hex[:10]}@example.com"
    with TestClient(app) as test_client:
        registered = test_client.post("/api/auth/register", json={
            "name": "Обычный клиент",
            "email": email,
            "password": "strong-pass-123"
        })
        token = registered.json()["access_token"]
        response = test_client.get("/api/owner/analytics", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 403
