#!/usr/bin/env bash
# Genere des commandes realistes pour alimenter le tableau de bord et Grafana pendant la demo.
# Usage : ./scripts/demo-traffic.sh [nombre_de_commandes] [http://localhost:8080]
set -uo pipefail
N="${1:-25}"
BASE="${2:-http://localhost:8080}"
NAMES=("Amira Ben Salah" "Youssef Trabelsi" "Salma Gharbi" "Mehdi Jaziri" "Ines Hammami" "Karim Bouaziz" "Nour Chaabane" "Rim Mejri")
CITIES=("Tunis" "Sfax" "Sousse" "Nabeul" "Ariana" "Bizerte" "Monastir" "Gabès")
ok=0; ko=0
for i in $(seq 1 "$N"); do
  idx=$((RANDOM % ${#NAMES[@]}))
  name="${NAMES[$idx]}"
  email="$(echo "$name" | tr 'A-Z ' 'a-z.')@exemple.tn"
  city="${CITIES[$((RANDOM % ${#CITIES[@]}))]}"
  p1=$((RANDOM % 10 + 1)); p2=$((RANDOM % 10 + 1))
  body="{\"customer\":{\"name\":\"$name\",\"email\":\"$email\",\"city\":\"$city\"},\"items\":[{\"product_id\":$p1,\"quantity\":$((RANDOM % 3 + 1))},{\"product_id\":$p2,\"quantity\":1}]}"
  code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$BASE/api/orders/orders" -H 'Content-Type: application/json' -d "$body")
  if [ "$code" = "201" ]; then ok=$((ok + 1)); else ko=$((ko + 1)); fi
  printf "\rCommandes : %d creees, %d refusees (stock/limite)" "$ok" "$ko"
  sleep 0.3
done
echo ""
