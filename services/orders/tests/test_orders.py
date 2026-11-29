import pytest

from app import create_app
from clients import ServiceUnavailable

ADMIN = {"X-API-Key": "test-key"}
CUSTOMER = {"name": "Amira Ben Salah", "email": "Amira@Example.tn", "city": "sfax", "phone": "+216 20 000 000"}


class FakeClients:
    """Double de test qui simule les services Catalogue et Notifications."""

    def __init__(self):
        self.products = {
            1: {"id": 1, "sku": "SAV-1", "name": "Savon", "category": "Savons", "price": 8.5, "stock": 10},
            2: {"id": 2, "sku": "HUI-1", "name": "Huile", "category": "Huiles", "price": 45.0, "stock": 1},
        }
        self.notifications = []
        self.catalogue_down = False
        self.notifications_down = False

    def get_product(self, pid):
        if self.catalogue_down:
            raise ServiceUnavailable("catalogue down")
        return self.products.get(pid)

    def reserve(self, pid, qty):
        p = self.products[pid]
        if p["stock"] < qty:
            return False, {"error": "Stock insuffisant", "available": p["stock"]}
        p["stock"] -= qty
        return True, {"product": p}

    def release(self, pid, qty):
        self.products[pid]["stock"] += qty

    def notify(self, payload):
        if self.notifications_down:
            raise ServiceUnavailable("notifications down")
        self.notifications.append(payload)
        return {"id": "n1"}

    def health(self, name):
        return {"service": name, "status": "up"}


@pytest.fixture()
def env():
    fake = FakeClients()
    app = create_app({"DATABASE_URL": "sqlite:///:memory:", "ADMIN_API_KEY": "test-key"}, clients=fake)
    return app.test_client(), fake


def order(items):
    return {"customer": CUSTOMER, "items": items}


def test_create_order_happy_path(env):
    client, fake = env
    r = client.post("/orders", json=order([{"product_id": 1, "quantity": 2}, {"product_id": 2, "quantity": 1}]))
    assert r.status_code == 201
    body = r.get_json()
    assert body["total"] == pytest.approx(62.0)
    assert body["status"] == "CONFIRMED"
    assert body["notification_status"] == "SENT"
    assert body["customer"]["email"] == "amira@example.tn"
    assert body["customer"]["city"] == "Sfax"
    assert fake.products[1]["stock"] == 8
    assert fake.notifications[0]["type"] == "ORDER_CONFIRMED"


def test_price_comes_from_catalogue_not_client(env):
    client, _ = env
    r = client.post("/orders", json=order([{"product_id": 1, "quantity": 1, "price": 0.001}]))
    assert r.get_json()["total"] == pytest.approx(8.5)


def test_duplicate_lines_are_merged(env):
    client, fake = env
    r = client.post("/orders", json=order([{"product_id": 1, "quantity": 1}, {"product_id": 1, "quantity": 2}]))
    assert len(r.get_json()["items"]) == 1
    assert fake.products[1]["stock"] == 7


def test_insufficient_stock_triggers_compensation(env):
    client, fake = env
    r = client.post("/orders", json=order([{"product_id": 1, "quantity": 3}, {"product_id": 2, "quantity": 5}]))
    assert r.status_code == 409
    assert fake.products[1]["stock"] == 10  # stock du produit 1 rendu
    assert client.get("/orders").get_json() == []


def test_unknown_product(env):
    client, _ = env
    assert client.post("/orders", json=order([{"product_id": 99, "quantity": 1}])).status_code == 400


def test_validation(env):
    client, _ = env
    assert client.post("/orders", json={"customer": {"name": "x", "email": "bad"}, "items": []}).status_code == 400
    assert client.post("/orders", json=order([{"product_id": 1, "quantity": 0}])).status_code == 400


def test_catalogue_down_returns_503(env):
    client, fake = env
    fake.catalogue_down = True
    assert client.post("/orders", json=order([{"product_id": 1, "quantity": 1}])).status_code == 503


def test_notifications_down_order_still_created(env):
    client, fake = env
    fake.notifications_down = True
    r = client.post("/orders", json=order([{"product_id": 1, "quantity": 1}]))
    assert r.status_code == 201
    assert r.get_json()["notification_status"] == "FAILED"


def test_status_workflow_and_cancel_releases_stock(env):
    client, fake = env
    oid = client.post("/orders", json=order([{"product_id": 1, "quantity": 4}])).get_json()["id"]
    assert client.patch(f"/orders/{oid}/status", json={"status": "SHIPPED"}).status_code == 401
    assert client.patch(f"/orders/{oid}/status", headers=ADMIN, json={"status": "DELIVERED"}).status_code == 409
    oid2 = client.post("/orders", json=order([{"product_id": 1, "quantity": 2}])).get_json()["id"]
    r = client.patch(f"/orders/{oid2}/status", headers=ADMIN, json={"status": "CANCELLED"})
    assert r.get_json()["status"] == "CANCELLED"
    assert fake.products[1]["stock"] == 6
    r = client.patch(f"/orders/{oid}/status", headers=ADMIN, json={"status": "shipped"})
    assert r.get_json()["status"] == "SHIPPED"
    assert fake.notifications[-1]["type"] == "ORDER_SHIPPED"


def test_list_filters(env):
    client, _ = env
    client.post("/orders", json=order([{"product_id": 1, "quantity": 1}]))
    assert len(client.get("/orders?email=amira@example.tn").get_json()) == 1
    assert client.get("/orders?status=SHIPPED").get_json() == []
    assert client.get("/orders?limit=abc").status_code == 400


def test_dependencies_endpoint(env):
    client, _ = env
    body = client.get("/health/dependencies").get_json()
    assert body["all_up"] is True
    assert {d["service"] for d in body["dependencies"]} == {"catalogue", "notifications"}
