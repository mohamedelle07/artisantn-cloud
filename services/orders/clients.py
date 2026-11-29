"""Clients HTTP vers les autres microservices (communication via le reseau Docker).

Les URL utilisent le nom DNS du service Docker Compose (ex. http://catalogue:5000) :
Docker resout ce nom vers le ou les conteneurs du service (repartition entre replicas).
"""
import time

import requests

from observability import current_request_id


class ServiceUnavailable(Exception):
    """Le service distant ne repond pas (panne, reseau, timeout)."""


class ServiceClients:
    def __init__(self, catalogue_url, notifications_url, timeout=3, retries=2):
        self.catalogue_url = catalogue_url.rstrip("/")
        self.notifications_url = notifications_url.rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self.http = requests.Session()

    # -------------------------------------------------------------- bas niveau
    def _call(self, method, url, retry=True, **kwargs):
        """Appel HTTP avec propagation du X-Request-ID et retry sur erreur reseau.

        retry=False pour les operations non idempotentes (reserve/release) :
        rejouer une reservation dont la reponse s'est perdue decrementerait deux fois le stock.
        """
        headers = kwargs.pop("headers", {})
        headers["X-Request-ID"] = current_request_id()
        last_exc = None
        for attempt in range((self.retries if retry else 0) + 1):
            try:
                return self.http.request(method, url, headers=headers, timeout=self.timeout, **kwargs)
            except requests.RequestException as exc:
                last_exc = exc
                time.sleep(0.3 * (attempt + 1))  # backoff progressif
        raise ServiceUnavailable(f"{url} injoignable : {last_exc.__class__.__name__}")

    # -------------------------------------------------------------- catalogue
    def get_product(self, product_id):
        r = self._call("GET", f"{self.catalogue_url}/products/{product_id}")
        if r.status_code == 404:
            return None
        if r.status_code >= 500:
            raise ServiceUnavailable(f"catalogue a repondu {r.status_code}")
        return r.json()

    def reserve(self, product_id, quantity):
        """Retourne (ok, payload). ok=False si stock insuffisant."""
        r = self._call("POST", f"{self.catalogue_url}/products/{product_id}/reserve", retry=False, json={"quantity": quantity})
        if r.status_code >= 500:
            raise ServiceUnavailable(f"catalogue a repondu {r.status_code}")
        return r.status_code == 200, r.json()

    def release(self, product_id, quantity):
        try:
            self._call("POST", f"{self.catalogue_url}/products/{product_id}/release", retry=False, json={"quantity": quantity})
        except ServiceUnavailable:
            pass  # journalise par l'appelant ; a rejouer manuellement

    # -------------------------------------------------------------- notifications
    def notify(self, payload):
        r = self._call("POST", f"{self.notifications_url}/notify", json=payload)
        if r.status_code not in (200, 201, 202):
            raise ServiceUnavailable(f"notifications a repondu {r.status_code}")
        return r.json()

    # -------------------------------------------------------------- supervision
    def health(self, name):
        base = {"catalogue": self.catalogue_url, "notifications": self.notifications_url}[name]
        start = time.perf_counter()
        try:
            r = self.http.get(f"{base}/health", headers={"X-Request-ID": current_request_id()}, timeout=2)
            body = r.json()
            return {
                "service": name,
                "url": base,
                "status": "up" if r.status_code == 200 else "degraded",
                "latency_ms": round((time.perf_counter() - start) * 1000, 1),
                "instance": body.get("instance"),
            }
        except Exception as exc:
            return {"service": name, "url": base, "status": "down", "error": exc.__class__.__name__}
