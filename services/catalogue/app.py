"""Service Catalogue - gestion des produits artisanaux (PostgreSQL).

Endpoints principaux :
    GET    /products                 liste (filtres ?category= & ?q=)
    GET    /products/<id>            detail
    POST   /products                 creation              (cle API admin)
    PUT    /products/<id>            modification          (cle API admin)
    DELETE /products/<id>            suppression           (cle API admin)
    POST   /products/<id>/reserve    reservation de stock  (appele par le service Commandes)
    POST   /products/<id>/release    liberation de stock   (compensation)
    GET    /categories               categories disponibles
    GET    /health                   etat du service
    GET    /metrics                  metriques Prometheus
"""
import os
import threading
import time
from datetime import datetime, timezone
from decimal import Decimal

import requests
from flask import Flask, jsonify, request
from sqlalchemy import (
    Column, DateTime, Integer, Numeric, String, Text, create_engine, func, or_, select, text, update,
)
from sqlalchemy.orm import declarative_base, sessionmaker

from observability import INSTANCE, current_request_id, init_observability

SERVICE = "catalogue"
Base = declarative_base()


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True)
    sku = Column(String(40), unique=True, nullable=False)
    name = Column(String(120), nullable=False)
    category = Column(String(60), nullable=False)
    description = Column(Text, default="")
    price = Column(Numeric(10, 3), nullable=False)  # dinars tunisiens (3 decimales = millimes)
    stock = Column(Integer, nullable=False, default=0)
    image = Column(String(16), default="")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            "id": self.id,
            "sku": self.sku,
            "name": self.name,
            "category": self.category,
            "description": self.description,
            "price": float(self.price),
            "stock": self.stock,
            "image": self.image,
            "in_stock": self.stock > 0,
        }


SEED_PRODUCTS = [
    ("SAV-OLV-01", "Savon à l'huile d'olive", "Savons", "Savon artisanal saponifié à froid, huile d'olive de Sfax.", "8.500", 120, "🧼"),
    ("SAV-JAS-02", "Savon au jasmin", "Savons", "Savon parfumé au jasmin tunisien, pour peaux sensibles.", "9.900", 80, "🌼"),
    ("SAV-ARG-03", "Savon à l'argile rouge", "Savons", "Argile de Tozeur, purifiant pour peaux grasses.", "10.500", 60, "🟥"),
    ("HUI-NER-01", "Huile essentielle de néroli", "Huiles essentielles", "Fleur d'oranger bigaradier du Cap Bon, 10 ml.", "45.000", 25, "🍊"),
    ("HUI-ROM-02", "Huile essentielle de romarin", "Huiles essentielles", "Romarin sauvage du Nord-Ouest, 10 ml.", "18.000", 40, "🌿"),
    ("HUI-GER-03", "Huile essentielle de géranium", "Huiles essentielles", "Géranium rosat, 10 ml.", "32.000", 15, "🌸"),
    ("COS-FIG-01", "Huile de pépins de figue de Barbarie", "Cosmétiques naturels", "Sérum anti-âge bio, 30 ml.", "79.000", 12, "🌵"),
    ("COS-ROS-02", "Eau de rose distillée", "Cosmétiques naturels", "Hydrolat de rose de l'Ariana, 200 ml.", "14.500", 70, "🌹"),
    ("COS-TFL-03", "Tfal (ghassoul) en poudre", "Cosmétiques naturels", "Argile lavante traditionnelle, 250 g.", "12.000", 50, "🏺"),
    ("COS-HEN-04", "Henné naturel de Gabès", "Cosmétiques naturels", "Henné pur pour cheveux, 200 g.", "11.000", 6, "🍃"),
]


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        DATABASE_URL=os.getenv("DATABASE_URL", "sqlite:///catalogue.db"),
        ADMIN_API_KEY=os.getenv("ADMIN_API_KEY", "changeme-admin-key"),
        NOTIFICATIONS_URL=os.getenv("NOTIFICATIONS_URL", ""),
        LOW_STOCK_THRESHOLD=int(os.getenv("LOW_STOCK_THRESHOLD", "5")),
        ADMIN_EMAIL=os.getenv("ADMIN_EMAIL", "stock@artisantn.tn"),
        SEED_DATA=os.getenv("SEED_DATA", "true").lower() == "true",
    )
    if config:
        app.config.update(config)

    log = init_observability(app, SERVICE)
    engine = _connect_with_retry(app.config["DATABASE_URL"], log)
    try:
        Base.metadata.create_all(engine)
    except Exception as exc:  # creation concurrente par plusieurs replicas
        log.warning(f"create_all ignore : {exc.__class__.__name__}")
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    if app.config["SEED_DATA"]:
        _seed(Session, log)

    # ------------------------------------------------------------------ helpers
    def require_admin():
        if request.headers.get("X-API-Key") != app.config["ADMIN_API_KEY"]:
            return jsonify(error="Cle API admin invalide ou absente (en-tete X-API-Key)"), 401
        return None

    def notify_low_stock(product_dict):
        url = app.config["NOTIFICATIONS_URL"]
        if not url:
            return
        payload = {
            "type": "LOW_STOCK",
            "channel": "email",
            "recipient": app.config["ADMIN_EMAIL"],
            "subject": f"Stock faible : {product_dict['name']}",
            "message": f"Il reste {product_dict['stock']} unite(s) de {product_dict['name']} ({product_dict['sku']}).",
            "metadata": {"product_id": product_dict["id"], "stock": product_dict["stock"]},
        }
        headers = {"X-Request-ID": current_request_id()}

        def _send():
            try:
                requests.post(f"{url}/notify", json=payload, headers=headers, timeout=3)
            except requests.RequestException as exc:
                log.warning(f"Alerte stock faible non envoyee : {exc}")

        threading.Thread(target=_send, daemon=True).start()

    def validate_product(data, partial=False):
        required = ["sku", "name", "category", "price"]
        if not partial:
            missing = [f for f in required if f not in data]
            if missing:
                return f"Champs obligatoires manquants : {', '.join(missing)}"
        if "price" in data:
            try:
                if Decimal(str(data["price"])) < 0:
                    return "Le prix doit etre positif"
            except Exception:
                return "Prix invalide"
        if "stock" in data and (not isinstance(data["stock"], int) or data["stock"] < 0):
            return "Le stock doit etre un entier positif"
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
        status = 200 if db == "up" else 503
        return jsonify(service=SERVICE, status="ok" if db == "up" else "degraded",
                       database=db, instance=INSTANCE), status

    @app.get("/products")
    def list_products():
        with Session() as s:
            query = select(Product).order_by(Product.category, Product.name)
            if category := request.args.get("category"):
                query = query.where(Product.category == category)
            if q := request.args.get("q"):
                like = f"%{q}%"
                query = query.where(or_(Product.name.ilike(like), Product.description.ilike(like)))
            products = [p.to_dict() for p in s.scalars(query)]
        return jsonify(products)

    @app.get("/categories")
    def categories():
        with Session() as s:
            rows = s.execute(
                select(Product.category, func.count(Product.id)).group_by(Product.category).order_by(Product.category)
            ).all()
        return jsonify([{"name": name, "products": count} for name, count in rows])

    @app.get("/products/<int:product_id>")
    def get_product(product_id):
        with Session() as s:
            product = s.get(Product, product_id)
            if not product:
                return jsonify(error="Produit introuvable"), 404
            return jsonify(product.to_dict())

    @app.post("/products")
    def create_product():
        if (denied := require_admin()):
            return denied
        data = request.get_json(silent=True) or {}
        if (err := validate_product(data)):
            return jsonify(error=err), 400
        with Session() as s:
            if s.scalar(select(Product).where(Product.sku == data["sku"])):
                return jsonify(error="SKU deja existant"), 409
            product = Product(
                sku=data["sku"], name=data["name"], category=data["category"],
                description=data.get("description", ""), price=Decimal(str(data["price"])),
                stock=data.get("stock", 0), image=data.get("image", "📦"),
            )
            s.add(product)
            s.commit()
            log.info(f"Produit cree : {product.sku}")
            return jsonify(product.to_dict()), 201

    @app.put("/products/<int:product_id>")
    def update_product(product_id):
        if (denied := require_admin()):
            return denied
        data = request.get_json(silent=True) or {}
        if (err := validate_product(data, partial=True)):
            return jsonify(error=err), 400
        with Session() as s:
            product = s.get(Product, product_id)
            if not product:
                return jsonify(error="Produit introuvable"), 404
            for field in ("name", "category", "description", "stock", "image"):
                if field in data:
                    setattr(product, field, data[field])
            if "price" in data:
                product.price = Decimal(str(data["price"]))
            s.commit()
            return jsonify(product.to_dict())

    @app.delete("/products/<int:product_id>")
    def delete_product(product_id):
        if (denied := require_admin()):
            return denied
        with Session() as s:
            product = s.get(Product, product_id)
            if not product:
                return jsonify(error="Produit introuvable"), 404
            s.delete(product)
            s.commit()
        return "", 204

    @app.post("/products/<int:product_id>/reserve")
    def reserve(product_id):
        """Decremente le stock de facon atomique (pas de survente meme sous forte charge)."""
        data = request.get_json(silent=True) or {}
        qty = data.get("quantity")
        if not isinstance(qty, int) or qty <= 0:
            return jsonify(error="quantity doit etre un entier > 0"), 400
        with Session() as s:
            result = s.execute(
                update(Product)
                .where(Product.id == product_id, Product.stock >= qty)
                .values(stock=Product.stock - qty, updated_at=datetime.now(timezone.utc))
            )
            s.commit()
            product = s.get(Product, product_id)
            if not product:
                return jsonify(error="Produit introuvable"), 404
            if result.rowcount == 0:
                return jsonify(error="Stock insuffisant", available=product.stock), 409
            payload = product.to_dict()
        log.info(f"Stock reserve : produit {product_id} x{qty} (reste {payload['stock']})")
        if payload["stock"] <= app.config["LOW_STOCK_THRESHOLD"]:
            notify_low_stock(payload)
        return jsonify(reserved=qty, product=payload)

    @app.post("/products/<int:product_id>/release")
    def release(product_id):
        """Operation de compensation : remet en stock une quantite precedemment reservee."""
        data = request.get_json(silent=True) or {}
        qty = data.get("quantity")
        if not isinstance(qty, int) or qty <= 0:
            return jsonify(error="quantity doit etre un entier > 0"), 400
        with Session() as s:
            result = s.execute(
                update(Product).where(Product.id == product_id).values(stock=Product.stock + qty)
            )
            s.commit()
            if result.rowcount == 0:
                return jsonify(error="Produit introuvable"), 404
            product = s.get(Product, product_id)
            payload = product.to_dict()
        log.info(f"Stock libere : produit {product_id} x{qty}")
        return jsonify(released=qty, product=payload)

    @app.errorhandler(404)
    def not_found(_):
        return jsonify(error="Ressource introuvable"), 404

    @app.errorhandler(500)
    def server_error(_):
        return jsonify(error="Erreur interne du service catalogue"), 500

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


def _seed(Session, log):
    with Session() as s:
        if s.scalar(select(func.count(Product.id))):
            return
        for sku, name, cat, desc, price, stock, img in SEED_PRODUCTS:
            s.add(Product(sku=sku, name=name, category=cat, description=desc,
                          price=Decimal(price), stock=stock, image=img))
        try:
            s.commit()
            log.info(f"{len(SEED_PRODUCTS)} produits de demonstration inseres")
        except Exception:
            # plusieurs replicas demarrant en meme temps : un seul seed gagne
            s.rollback()
