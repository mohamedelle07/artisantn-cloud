"""Service Commandes - prise et suivi des commandes (PostgreSQL).

Orchestration d'une commande (pattern Saga simplifie) :
    1. lecture des prix officiels dans le service Catalogue      (GET  /products/<id>)
    2. reservation atomique du stock pour chaque article          (POST /products/<id>/reserve)
       -> en cas d'echec, compensation : liberation du stock deja reserve
    3. enregistrement de la commande dans la base orders-db
    4. notification du client via le service Notifications        (POST /notify)
       -> si le service est en panne, la commande reste valide (degradation gracieuse)

Endpoints :
    POST  /orders                  creer une commande
    GET   /orders                  lister (?status= & ?email= & ?limit=)
    GET   /orders/<id>             detail
    PATCH /orders/<id>/status      changer le statut (cle API admin) -> notifie le client
    GET   /health                  etat du service
    GET   /health/dependencies     etat des services dont depend Commandes
    GET   /metrics                 metriques Prometheus
"""
import os
import re
import secrets
import time
from datetime import datetime, timezone
from decimal import Decimal

from flask import Flask, jsonify, request
from prometheus_client import Counter
from sqlalchemy import Column, DateTime, ForeignKey, Integer, Numeric, String, create_engine, select, text
from sqlalchemy.orm import declarative_base, relationship, selectinload, sessionmaker

from clients import ServiceClients, ServiceUnavailable
from observability import INSTANCE, init_observability

SERVICE = "orders"
Base = declarative_base()
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
STATUSES = ["CONFIRMED", "SHIPPED", "DELIVERED", "CANCELLED"]
TRANSITIONS = {
    "CONFIRMED": {"SHIPPED", "CANCELLED"},
    "SHIPPED": {"DELIVERED"},
    "DELIVERED": set(),
    "CANCELLED": set(),
}
STATUS_MESSAGES = {
    "CONFIRMED": "Votre commande {ref} est confirmée. Montant : {total:.3f} TND. Merci !",
    "SHIPPED": "Bonne nouvelle : votre commande {ref} a été expédiée.",
    "DELIVERED": "Votre commande {ref} a été livrée. Merci pour votre confiance !",
    "CANCELLED": "Votre commande {ref} a été annulée.",
}

ORDERS_CREATED = Counter("orders_created_total", "Commandes creees", ["city"])
ORDERS_REJECTED = Counter("orders_rejected_total", "Commandes refusees", ["reason"])
REVENUE = Counter("orders_revenue_tnd_total", "Chiffre d'affaires cumule (TND)")


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True)
    reference = Column(String(30), unique=True, nullable=False)
    customer_name = Column(String(120), nullable=False)
    customer_email = Column(String(160), nullable=False, index=True)
    customer_phone = Column(String(30), default="")
    city = Column(String(80), default="")
    address = Column(String(255), default="")
    status = Column(String(20), nullable=False, default="CONFIRMED")
    total = Column(Numeric(12, 3), nullable=False)
    notification_status = Column(String(20), default="PENDING")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc))
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan", lazy="selectin")

    def to_dict(self):
        return {
            "id": self.id,
            "reference": self.reference,
            "customer": {"name": self.customer_name, "email": self.customer_email,
                         "phone": self.customer_phone, "city": self.city, "address": self.address},
            "status": self.status,
            "total": float(self.total),
            "notification_status": self.notification_status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "items": [i.to_dict() for i in self.items],
        }


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    product_id = Column(Integer, nullable=False)
    sku = Column(String(40), nullable=False)
    name = Column(String(120), nullable=False)
    category = Column(String(60), default="")
    unit_price = Column(Numeric(10, 3), nullable=False)
    quantity = Column(Integer, nullable=False)
    order = relationship("Order", back_populates="items")

    def to_dict(self):
        return {
            "product_id": self.product_id, "sku": self.sku, "name": self.name, "category": self.category,
            "unit_price": float(self.unit_price), "quantity": self.quantity,
            "line_total": float(self.unit_price * self.quantity),
        }


def create_app(config=None, clients=None):
    app = Flask(__name__)
    app.config.update(
        DATABASE_URL=os.getenv("DATABASE_URL", "sqlite:///orders.db"),
        CATALOGUE_URL=os.getenv("CATALOGUE_URL", "http://catalogue:5000"),
        NOTIFICATIONS_URL=os.getenv("NOTIFICATIONS_URL", "http://notifications:3000"),
        ADMIN_API_KEY=os.getenv("ADMIN_API_KEY", "changeme-admin-key"),
        MAX_ITEMS_PER_ORDER=int(os.getenv("MAX_ITEMS_PER_ORDER", "20")),
    )
    if config:
        app.config.update(config)

    log = init_observability(app, SERVICE)
    engine = _connect_with_retry(app.config["DATABASE_URL"], log)
    try:
        Base.metadata.create_all(engine)
    except Exception as exc:
        log.warning(f"create_all ignore : {exc.__class__.__name__}")
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    svc = clients or ServiceClients(app.config["CATALOGUE_URL"], app.config["NOTIFICATIONS_URL"])

    # ------------------------------------------------------------------ helpers
    def send_notification(order, status):
        """Notifie le client. Retourne SENT ou FAILED sans jamais faire echouer la commande."""
        payload = {
            "type": f"ORDER_{status}",
            "channel": "email",
            "recipient": order.customer_email,
            "subject": f"Commande {order.reference}",
            "message": STATUS_MESSAGES[status].format(ref=order.reference, total=float(order.total)),
            "metadata": {"order_id": order.id, "reference": order.reference, "status": status},
        }
        try:
            svc.notify(payload)
            return "SENT"
        except ServiceUnavailable as exc:
            log.warning(f"Notification non envoyee pour {order.reference} : {exc}")
            return "FAILED"

    def validate(data):
        customer = data.get("customer") or {}
        items = data.get("items") or []
        if not customer.get("name") or not EMAIL_RE.match(customer.get("email", "")):
            return "customer.name et un customer.email valide sont obligatoires"
        if not isinstance(items, list) or not items:
            return "items doit contenir au moins un article"
        if len(items) > app.config["MAX_ITEMS_PER_ORDER"]:
            return f"Maximum {app.config['MAX_ITEMS_PER_ORDER']} lignes par commande"
        for it in items:
            if not isinstance(it.get("product_id"), int) or not isinstance(it.get("quantity"), int) \
                    or it["quantity"] <= 0:
                return "Chaque article doit avoir un product_id et une quantity entiers (> 0)"
        return None

    # ------------------------------------------------------------------ routes
    @app.get("/health")
    def health():
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            db = "up"
        except Exception:
            db = "down"
        return jsonify(service=SERVICE, status="ok" if db == "up" else "degraded",
                       database=db, instance=INSTANCE), (200 if db == "up" else 503)

    @app.get("/health/dependencies")
    def dependencies():
        """Preuve de la communication inter-services : Commandes interroge ses dependances."""
        deps = [svc.health("catalogue"), svc.health("notifications")]
        return jsonify(service=SERVICE, instance=INSTANCE, dependencies=deps,
                       all_up=all(d["status"] == "up" for d in deps))

    @app.post("/orders")
    def create_order():
        data = request.get_json(silent=True) or {}
        if (err := validate(data)):
            ORDERS_REJECTED.labels("validation").inc()
            return jsonify(error=err), 400

        # Regroupe les lignes d'un meme produit
        wanted = {}
        for it in data["items"]:
            wanted[it["product_id"]] = wanted.get(it["product_id"], 0) + it["quantity"]

        reserved, lines = [], []
        try:
            for product_id, qty in wanted.items():
                product = svc.get_product(product_id)
                if product is None:
                    raise LookupError(f"Produit {product_id} introuvable")
                ok, body = svc.reserve(product_id, qty)
                if not ok:
                    raise ValueError(f"Stock insuffisant pour « {product['name']} » "
                                     f"(demandé {qty}, disponible {body.get('available', 0)})")
                reserved.append((product_id, qty))
                lines.append((product, qty))
        except (LookupError, ValueError, ServiceUnavailable) as exc:
            for product_id, qty in reserved:  # compensation
                svc.release(product_id, qty)
            if isinstance(exc, ServiceUnavailable):
                ORDERS_REJECTED.labels("catalogue_unavailable").inc()
                log.error(f"Catalogue indisponible : {exc}")
                return jsonify(error="Service catalogue indisponible, réessayez plus tard"), 503
            ORDERS_REJECTED.labels("stock" if isinstance(exc, ValueError) else "unknown_product").inc()
            return jsonify(error=str(exc)), (409 if isinstance(exc, ValueError) else 400)

        customer = data["customer"]
        try:
            with Session() as s:
                order = Order(
                    reference=f"CMD-{datetime.now(timezone.utc):%Y%m%d}-{secrets.token_hex(3).upper()}",
                    customer_name=customer["name"].strip(),
                    customer_email=customer["email"].strip().lower(),
                    customer_phone=customer.get("phone", ""),
                    city=customer.get("city", "").strip().title(),
                    address=customer.get("address", ""),
                    total=Decimal("0"),
                )
                total = Decimal("0")
                for product, qty in lines:
                    price = Decimal(str(product["price"]))
                    total += price * qty
                    order.items.append(OrderItem(product_id=product["id"], sku=product["sku"], name=product["name"],
                                                 category=product.get("category", ""), unit_price=price, quantity=qty))
                order.total = total
                s.add(order)
                s.commit()
                order.notification_status = send_notification(order, "CONFIRMED")
                s.commit()
                result = order.to_dict()
        except Exception:
            for product_id, qty in reserved:  # la base a echoue : on rend le stock
                svc.release(product_id, qty)
            log.exception("Echec d'enregistrement de la commande")
            return jsonify(error="Impossible d'enregistrer la commande"), 500

        ORDERS_CREATED.labels(result["customer"]["city"] or "Inconnue").inc()
        REVENUE.inc(result["total"])
        log.info(f"Commande {result['reference']} creee ({result['total']:.3f} TND, "
                 f"notification {result['notification_status']})")
        return jsonify(result), 201

    @app.get("/orders")
    def list_orders():
        try:
            limit = max(1, min(int(request.args.get("limit", 500)), 2000))
        except ValueError:
            return jsonify(error="limit doit etre un entier"), 400
        with Session() as s:
            q = select(Order).options(selectinload(Order.items)).order_by(Order.created_at.desc()).limit(limit)
            if status := request.args.get("status"):
                q = q.where(Order.status == status.upper())
            if email := request.args.get("email"):
                q = q.where(Order.customer_email == email.lower())
            return jsonify([o.to_dict() for o in s.scalars(q)])

    @app.get("/orders/<int:order_id>")
    def get_order(order_id):
        with Session() as s:
            order = s.get(Order, order_id)
            if not order:
                return jsonify(error="Commande introuvable"), 404
            return jsonify(order.to_dict())

    @app.patch("/orders/<int:order_id>/status")
    def change_status(order_id):
        if request.headers.get("X-API-Key") != app.config["ADMIN_API_KEY"]:
            return jsonify(error="Cle API admin invalide ou absente (en-tete X-API-Key)"), 401
        new_status = str((request.get_json(silent=True) or {}).get("status", "")).upper()
        if new_status not in STATUSES:
            return jsonify(error=f"Statut invalide. Valeurs : {', '.join(STATUSES)}"), 400
        with Session() as s:
            order = s.get(Order, order_id)
            if not order:
                return jsonify(error="Commande introuvable"), 404
            if new_status not in TRANSITIONS[order.status]:
                return jsonify(error=f"Transition {order.status} -> {new_status} interdite"), 409
            if new_status == "CANCELLED":
                for item in order.items:
                    svc.release(item.product_id, item.quantity)
            order.status = new_status
            order.notification_status = send_notification(order, new_status)
            s.commit()
            log.info(f"Commande {order.reference} -> {new_status}")
            return jsonify(order.to_dict())

    @app.errorhandler(404)
    def not_found(_):
        return jsonify(error="Ressource introuvable"), 404

    return app


def _connect_with_retry(url, log, attempts=30, delay=2):
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url:
            from sqlalchemy.pool import StaticPool
            kwargs["poolclass"] = StaticPool
    engine = create_engine(url, **kwargs)
    for attempt in range(1, attempts + 1):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            log.info("Connexion a la base de donnees etablie")
            return engine
        except Exception as exc:
            log.warning(f"Base indisponible (tentative {attempt}/{attempts}) : {exc.__class__.__name__}")
            time.sleep(delay)
    raise RuntimeError("Impossible de se connecter a la base de donnees")
