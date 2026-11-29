import pytest

from app import SEED_PRODUCTS, create_app

ADMIN = {"X-API-Key": "test-key"}


@pytest.fixture()
def client():
    app = create_app({"DATABASE_URL": "sqlite:///:memory:", "ADMIN_API_KEY": "test-key"})
    app.config["TESTING"] = True
    return app.test_client()


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.get_json()["database"] == "up"


def test_seed_and_list(client):
    r = client.get("/products")
    assert r.status_code == 200
    assert len(r.get_json()) == len(SEED_PRODUCTS)


def test_filter_by_category(client):
    r = client.get("/products?category=Savons")
    assert all(p["category"] == "Savons" for p in r.get_json())
    assert len(r.get_json()) == 3


def test_create_requires_api_key(client):
    r = client.post("/products", json={"sku": "X", "name": "X", "category": "Test", "price": 1})
    assert r.status_code == 401


def test_create_and_get_product(client):
    r = client.post("/products", headers=ADMIN,
                    json={"sku": "TST-1", "name": "Test", "category": "Test", "price": 12.5, "stock": 3})
    assert r.status_code == 201
    pid = r.get_json()["id"]
    assert client.get(f"/products/{pid}").get_json()["price"] == 12.5


def test_duplicate_sku_rejected(client):
    body = {"sku": "SAV-OLV-01", "name": "Doublon", "category": "Savons", "price": 1}
    assert client.post("/products", headers=ADMIN, json=body).status_code == 409


def test_validation_errors(client):
    assert client.post("/products", headers=ADMIN, json={"name": "incomplet"}).status_code == 400
    body = {"sku": "NEG", "name": "n", "category": "c", "price": -3}
    assert client.post("/products", headers=ADMIN, json=body).status_code == 400


def test_reserve_and_release(client):
    before = client.get("/products/1").get_json()["stock"]
    r = client.post("/products/1/reserve", json={"quantity": 2})
    assert r.status_code == 200
    assert r.get_json()["product"]["stock"] == before - 2
    r = client.post("/products/1/release", json={"quantity": 2})
    assert r.get_json()["product"]["stock"] == before


def test_reserve_insufficient_stock(client):
    stock = client.get("/products/1").get_json()["stock"]
    r = client.post("/products/1/reserve", json={"quantity": stock + 1})
    assert r.status_code == 409
    assert r.get_json()["available"] == stock


def test_reserve_unknown_product(client):
    assert client.post("/products/999/reserve", json={"quantity": 1}).status_code == 404


def test_update_and_delete(client):
    assert client.put("/products/2", headers=ADMIN, json={"stock": 42}).get_json()["stock"] == 42
    assert client.delete("/products/2", headers=ADMIN).status_code == 204
    assert client.get("/products/2").status_code == 404


def test_metrics_and_correlation_id(client):
    r = client.get("/products", headers={"X-Request-ID": "abc-123"})
    assert r.headers["X-Request-ID"] == "abc-123"
    assert b"http_requests_total" in client.get("/metrics").data
