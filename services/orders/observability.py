"""Observabilite commune : logs structures, identifiant de correlation, metriques Prometheus.

Chaque microservice embarque sa propre copie de ce module (pas de librairie partagee)
afin de rester deployable independamment des autres services.
"""
import json
import logging
import socket
import sys
import time
import uuid

from flask import Response, g, request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

INSTANCE = socket.gethostname()

REQUESTS = Counter(
    "http_requests_total", "Nombre de requetes HTTP", ["service", "method", "endpoint", "status"]
)
LATENCY = Histogram(
    "http_request_duration_seconds", "Duree des requetes HTTP", ["service", "endpoint"]
)


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
            "level": record.levelname,
            "service": getattr(record, "service", "-"),
            "instance": INSTANCE,
            "request_id": getattr(record, "request_id", "-"),
            "msg": record.getMessage(),
        }
        return json.dumps(payload, ensure_ascii=False)


class ServiceLogger(logging.LoggerAdapter):
    """Ajoute automatiquement le nom du service et l'identifiant de requete courant."""

    def process(self, msg, kwargs):
        extra = dict(self.extra)
        extra["request_id"] = current_request_id()
        extra.update(kwargs.get("extra") or {})
        kwargs["extra"] = extra
        return msg, kwargs


def get_logger(service_name):
    logger = logging.getLogger(service_name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return ServiceLogger(logger, {"service": service_name})


def current_request_id():
    """Identifiant de correlation de la requete en cours ('-' hors requete)."""
    try:
        return g.request_id
    except (AttributeError, RuntimeError):
        return "-"


def init_observability(app, service_name):
    """Ajoute X-Request-ID, logs d'acces, /metrics et les compteurs Prometheus."""
    log = get_logger(service_name)
    app.json.sort_keys = False  # garde l'ordre metier des cles (ex. CA trie par ville)

    @app.before_request
    def _start():
        g.request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        g.start = time.perf_counter()

    @app.after_request
    def _finish(response):
        endpoint = request.url_rule.rule if request.url_rule else "unmatched"
        elapsed = time.perf_counter() - getattr(g, "start", time.perf_counter())
        if endpoint != "/metrics":
            REQUESTS.labels(service_name, request.method, endpoint, response.status_code).inc()
            LATENCY.labels(service_name, endpoint).observe(elapsed)
            log.info(f"{request.method} {request.path} -> {response.status_code} ({elapsed * 1000:.1f} ms)")
        response.headers["X-Request-ID"] = g.request_id
        response.headers["X-Served-By"] = f"{service_name}@{INSTANCE}"
        return response

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)

    return log
