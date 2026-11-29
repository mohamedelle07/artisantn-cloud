#!/usr/bin/env bash
# Sauvegarde immediate des 3 bases (PostgreSQL x2 + MongoDB) dans ./backups
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p backups
TS=$(date +%Y%m%d-%H%M%S)
docker compose exec -T catalogue-db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip > "backups/catalogue-$TS.sql.gz"
docker compose exec -T orders-db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip > "backups/orders-$TS.sql.gz"
docker compose exec -T notifications-db sh -c 'mongodump --quiet --archive --gzip -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin --db notifications' > "backups/notifications-$TS.archive.gz"
ls -lh backups | tail -n 5
echo "Sauvegarde $TS terminee."
