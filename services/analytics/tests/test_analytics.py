import pytest

from app import compute_summary, create_app, segment_customers


def make_order(email, total, status="CONFIRMED", city="Tunis", day="2026-11-20"):
    return {
        "status": status, "total": total, "created_at": f"{day}T10:00:00+00:00",
        "customer": {"email": email, "name": email.split("@")[0], "city": city},
        "items": [{"name": "Savon", "category": "Savons", "quantity": 2, "line_total": total}],
    }


ORDERS = [
    make_order("a@x.tn", 100.0, city="Sfax"),
    make_order("a@x.tn", 150.0, city="Sfax", day="2026-11-25"),
    make_order("b@x.tn", 20.0),
    make_order("c@x.tn", 999.0, status="CANCELLED"),
]
PRODUCTS = [
    {"id": 1, "name": "Savon", "price": 10.0, "stock": 3},
    {"id": 2, "name": "Huile", "price": 40.0, "stock": 50},
]


class FakeSource:
    def __init__(self, fail=False):
        self.fail = fail

    def orders(self):
        if self.fail:
            raise RuntimeError("down")
        return ORDERS

    def products(self):
        return PRODUCTS


def test_summary_kpis():
    from datetime import date
    s = compute_summary(ORDERS, PRODUCTS, low_stock_threshold=5, today=date(2026, 11, 29))
    assert s["orders_count"] == 3
    assert s["cancelled_count"] == 1
    assert s["revenue_tnd"] == 270.0
    assert s["average_basket_tnd"] == 90.0
    assert s["unique_customers"] == 2
    assert s["repeat_customer_rate"] == 0.5
    assert list(s["revenue_by_city"]) == ["Sfax", "Tunis"]
    assert s["low_stock"] == [{"id": 1, "name": "Savon", "stock": 3}]
    assert s["stock_value_tnd"] == 2030.0
    assert len(s["orders_last_14_days"]) == 14
    assert {"date": "2026-11-25", "orders": 1} in s["orders_last_14_days"]


def test_empty_data():
    s = compute_summary([], [])
    assert s["average_basket_tnd"] == 0.0 and s["revenue_tnd"] == 0


def test_segmentation():
    seg = segment_customers(ORDERS)
    by_email = {c["email"]: c for c in seg["customers"]}
    assert by_email["a@x.tn"]["segment"] == "VIP"
    assert by_email["b@x.tn"]["segment"] == "Nouveau"
    assert "c@x.tn" not in by_email


@pytest.fixture()
def client():
    app = create_app({"ANALYTICS_DB": ":memory:", "SNAPSHOT_MIN_INTERVAL": 0}, source=FakeSource())
    return app.test_client()


def test_endpoints_and_history(client):
    assert client.get("/health").status_code == 200
    assert client.get("/analytics/summary").get_json()["orders_count"] == 3
    client.get("/analytics/summary")
    assert len(client.get("/analytics/history").get_json()) == 2
    assert client.get("/analytics/customers").get_json()["segments"]["VIP"] == 1


def test_source_down_returns_503():
    app = create_app({"ANALYTICS_DB": ":memory:"}, source=FakeSource(fail=True))
    assert app.test_client().get("/analytics/summary").status_code == 503
