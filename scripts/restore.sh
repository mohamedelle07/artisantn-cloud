#!/usr/bin/env bash
# Restauration d'une base PostgreSQL a partir d'un dump.
# Usage : ./scripts/restore.sh catalogue backups/catalogue-20261130-101500.sql.gz
set -euo pipefail
cd "$(dirname "$0")/.."
SERVICE="${1:?catalogue ou orders}"
FILE="${2:?chemin du fichier .sql.gz}"
echo "Restauration de $SERVICE depuis $FILE (le schema existant est remplace)..."
docker compose stop "$SERVICE"
docker compose exec -T "$SERVICE-db" sh -c 'psql -q -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"'
gunzip -c "$FILE" | docker compose exec -T "$SERVICE-db" sh -c 'psql -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
docker compose start "$SERVICE"
echo "Restauration terminee."
