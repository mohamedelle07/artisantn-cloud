#!/usr/bin/env bash
# Test de bout en bout de la plateforme lancee avec docker compose (utilise aussi par la CI).
# Usage : ./scripts/smoke-test.sh [http://localhost:8080]
set -euo pipefail
BASE="${1:-http://localhost:8080}"
pass() { echo "  [OK] $1"; }
fail() { echo "  [ECHEC] $1"; exit 1; }

echo "==> Attente de la passerelle et des services ($BASE)"
for i in $(seq 1 60); do
  ok=0
  for svc in catalogue orders notifications analytics; do
    curl -fsS "$BASE/api/$svc/health" > /dev/null 2>&1 && ok=$((ok + 1))
  done
  [ "$ok" -eq 4 ] && break
  sleep 3
done
[ "$ok" -eq 4 ] || fail "tous les services ne sont pas en ligne apres 3 minutes"
pass "4 microservices en ligne derriere la passerelle"

echo "==> Catalogue"
products=$(curl -fsS "$BASE/api/catalogue/products")
echo "$products" | grep -q '"sku"' || fail "GET /products ne renvoie pas de produits"
pass "GET /products"

echo "==> Communication inter-services"
deps=$(curl -fsS "$BASE/api/orders/health/dependencies")
echo "$deps" | grep -q '"all_up": *true' || fail "orders ne joint pas catalogue/notifications : $deps"
pass "orders -> catalogue et orders -> notifications"

echo "==> Commande de bout en bout"
order=$(curl -fsS -X POST "$BASE/api/orders/orders" -H 'Content-Type: application/json' \
  -H 'X-Request-ID: smoke-test-001' \
  -d '{"customer":{"name":"Test CI","email":"ci@artisantn.tn","city":"Tunis"},"items":[{"product_id":1,"quantity":1}]}')
echo "$order" | grep -q '"status": *"CONFIRMED"' || fail "POST /orders : $order"
echo "$order" | grep -q '"notification_status": *"SENT"' || fail "notification non envoyee : $order"
pass "POST /orders (stock reserve + commande enregistree + notification envoyee)"

sleep 1
notifs=$(curl -fsS "$BASE/api/notifications/notifications?recipient=ci@artisantn.tn")
echo "$notifs" | grep -q 'ORDER_CONFIRMED' || fail "notification absente de MongoDB"
echo "$notifs" | grep -q 'smoke-test-001' || fail "X-Request-ID non propage jusqu'a notifications"
pass "notification stockee dans MongoDB avec le meme X-Request-ID"

echo "==> Stock insuffisant -> 409"
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$BASE/api/orders/orders" -H 'Content-Type: application/json' \
  -d '{"customer":{"name":"Test CI","email":"ci@artisantn.tn"},"items":[{"product_id":1,"quantity":100000}]}')
[ "$code" = "409" ] || fail "attendu 409, obtenu $code"
pass "commande refusee proprement"

echo "==> Analytics"
summary=$(curl -fsS "$BASE/api/analytics/analytics/summary")
echo "$summary" | grep -q '"orders_count"' || fail "GET /analytics/summary : $summary"
pass "GET /analytics/summary"

echo "==> Securite : /metrics non expose publiquement"
code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/api/catalogue/metrics")
[ "$code" = "403" ] || fail "attendu 403, obtenu $code"
pass "metriques reservees au reseau interne"

echo ""
echo "Tous les tests de bout en bout sont passes."
