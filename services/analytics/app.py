"""Service Analytics (bonus) - exploitation des donnees clients et ventes (SQLite).

Repond au probleme identifie « faible exploitation des donnees clients ».
Le service ne lit jamais directement les bases des autres services : il passe par
leurs API REST (principe « database per service »), puis historise des indicateurs
dans sa propre base SQLite (volume Docker).

Endpoints :
    GET /analytics/summary     KPI : CA, panier moyen, top produits, CA par ville/categorie...
    GET /analytics/customers   segmentation clients (VIP / Fidele / Nouveau)
    GET /analytics/history     historique des snapshots de KPI
    GET /health, GET /metrics
"""
import os
import sqlite3
import threading
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import requests
from flask import Flask, jsonify, request

from observability import INSTANCE, current_request_id, init_observability

SERVICE = "analytics"


class DataSource:
    """Recupere les donnees via les API des services Commandes et Catalogue."""

    def __init__(self, orders_url, catalogue_url):
        self.orders_url = orders_url.rstrip("/")
        self.catalogue_url = catalogue_url.rstrip("/")

    def _get(self, url):
        r = requests.get(url, headers={"X-Request-ID": current_request_id()}, timeout=5)
        r.raise_for_status()
        return r.json()

    def orders(self):
        return self._get(f"{self.orders_url}/orders?limit=2000")

    def products(self):
        return self._get(f"{self.catalogue_url}/products")


def compute_summary(orders, products, low_stock_threshold=5, today=None):
    today = today or datetime.now(timezone.utc).date()
    valid = [o for o in orders if o["status"] != "CANCELLED"]
    revenue = sum(o["total"] for o in valid)
    by_city, by_category = defaultdict(float), defaultdict(float)
    qty_by_product, rev_by_product = Counter(), defaultdict(float)
    per_day = Counter()
    customers = Counter()

    for o in valid:
        by_city[o["customer"].get("city") or "Inconnue"] += o["total"]
        customers[o["customer"]["email"]] += 1
        if o.get("created_at"):
            per_day[o["created_at"][:10]] += 1
        for it in o["items"]:
            by_category[it.get("category") or "Autre"] += it["line_total"]
            qty_by_product[it["name"]] += it["quantity"]
            rev_by_product[it["name"]] += it["line_total"]

    days = [(today - timedelta(days=i)).isoformat() for i in range(13, -1, -1)]
    repeat = sum(1 for c in customers.values() if c > 1)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "orders_count": len(valid),
        "cancelled_count": len(orders) - len(valid),
        "revenue_tnd": round(revenue, 3),
        "average_basket_tnd": round(revenue / len(valid), 3) if valid else 0.0,
        "unique_customers": len(customers),
        "repeat_customer_rate": round(repeat / len(customers), 3) if customers else 0.0,
        "orders_by_status": dict(Counter(o["status"] for o in orders)),
        "revenue_by_city": dict(sorted(((k, round(v, 3)) for k, v in by_city.items()), key=lambda x: -x[1])),
        "revenue_by_category": dict(sorted(((k, round(v, 3)) for k, v in by_category.items()), key=lambda x: -x[1])),
        "top_products": [
            {"name": name, "quantity": q, "revenue_tnd": round(rev_by_product[name], 3)}
            for name, q in qty_by_product.most_common(5)
        ],
        "orders_last_14_days": [{"date": d, "orders": per_day.get(d, 0)} for d in days],
        "low_stock": [
            {"id": p["id"], "name": p["name"], "stock": p["stock"]}
            for p in sorted(products, key=lambda p: p["stock"]) if p["stock"] <= low_stock_threshold
        ],
        "stock_value_tnd": round(sum(p["price"] * p["stock"] for p in products), 3),
    }


def segment_customers(orders):
    stats = {}
    for o in orders:
        if o["status"] == "CANCELLED":
            continue
        c = o["customer"]
        s = stats.setdefault(c["email"], {"email": c["email"], "name": c["name"], "city": c.get("city", ""),
                                          "orders": 0, "total_spent_tnd": 0.0, "last_order": ""})
        s["orders"] += 1
        s["total_spent_tnd"] = round(s["total_spent_tnd"] + o["total"], 3)
        s["last_order"] = max(s["last_order"], o.get("created_at") or "")
    for s in stats.values():
        if s["total_spent_tnd"] >= 200 or s["orders"] >= 3:
            s["segment"] = "VIP"
        elif s["orders"] >= 2:
            s["segment"] = "Fidèle"
        else:
            s["segment"] = "Nouveau"
    customers = sorted(stats.values(), key=lambda s: -s["total_spent_tnd"])
    return {"customers": customers, "segments": dict(Counter(s["segment"] for s in customers))}


def create_app(config=None, source=None):
    app = Flask(__name__)
    app.config.update(
        ANALYTICS_DB=os.getenv("ANALYTICS_DB", "analytics.db"),
        ORDERS_URL=os.getenv("ORDERS_URL", "http://orders:5000"),
        CATALOGUE_URL=os.getenv("CATALOGUE_URL", "http://catalogue:5000"),
        LOW_STOCK_THRESHOLD=int(os.getenv("LOW_STOCK_THRESHOLD", "5")),
        SNAPSHOT_MIN_INTERVAL=int(os.getenv("SNAPSHOT_MIN_INTERVAL", "60")),
    )
    if config:
        app.config.update(config)
    log = init_observability(app, SERVICE)
    src = source or DataSource(app.config["ORDERS_URL"], app.config["CATALOGUE_URL"])

    db_path = app.config["ANALYTICS_DB"]
    if db_path != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    lock = threading.Lock()
    with lock:
        conn.execute("""CREATE TABLE IF NOT EXISTS kpi_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            taken_at TEXT NOT NULL,
            orders_count INTEGER NOT NULL,
            revenue_tnd REAL NOT NULL,
            average_basket_tnd REAL NOT NULL,
            unique_customers INTEGER NOT NULL)""")
        conn.commit()

    def save_snapshot(summary):
        with lock:
            last = conn.execute("SELECT taken_at FROM kpi_snapshots ORDER BY id DESC LIMIT 1").fetchone()
            if last:
                age = datetime.now(timezone.utc) - datetime.fromisoformat(last[0])
                if age.total_seconds() < app.config["SNAPSHOT_MIN_INTERVAL"]:
                    return
            conn.execute(
                "INSERT INTO kpi_snapshots (taken_at, orders_count, revenue_tnd, average_basket_tnd, unique_customers)"
                " VALUES (?, ?, ?, ?, ?)",
                (datetime.now(timezone.utc).isoformat(timespec="seconds"), summary["orders_count"],
                 summary["revenue_tnd"], summary["average_basket_tnd"], summary["unique_customers"]))
            conn.commit()

    def fetch():
        try:
            return src.orders(), src.products(), None
        except Exception as exc:
            log.error(f"Source de donnees indisponible : {exc}")
            return None, None, (jsonify(error="Services Commandes/Catalogue indisponibles"), 503)

    @app.get("/health")
    def health():
        try:
            with lock:
                conn.execute("SELECT 1")
            db = "up"
        except Exception:
            db = "down"
        return jsonify(service=SERVICE, status="ok" if db == "up" else "degraded",
                       database=f"sqlite:{db}", instance=INSTANCE), (200 if db == "up" else 503)

    @app.get("/analytics/summary")
    def summary():
        orders, products, err = fetch()
        if err:
            return err
        result = compute_summary(orders, products, app.config["LOW_STOCK_THRESHOLD"])
        save_snapshot(result)
        return jsonify(result)

    @app.get("/analytics/customers")
    def customers():
        orders, _, err = fetch()
        if err:
            return err
        return jsonify(segment_customers(orders))

    @app.get("/analytics/history")
    def history():
        limit = request.args.get("limit", "50")
        limit = int(limit) if limit.isdigit() else 50
        with lock:
            rows = conn.execute(
                "SELECT taken_at, orders_count, revenue_tnd, average_basket_tnd, unique_customers "
                "FROM kpi_snapshots ORDER BY id DESC LIMIT ?", (min(limit, 500),)).fetchall()
        keys = ["taken_at", "orders_count", "revenue_tnd", "average_basket_tnd", "unique_customers"]
        return jsonify([dict(zip(keys, r)) for r in reversed(rows)])

    @app.errorhandler(404)
    def not_found(_):
        return jsonify(error="Ressource introuvable"), 404

    return app
