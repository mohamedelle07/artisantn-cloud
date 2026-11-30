# ArtisanTN Cloud – Cloudifier une PME e-business avec des microservices

![CI/CD](https://github.com/<mohamedelle07>/artisantn-cloud/actions/workflows/ci.yml/badge.svg)

Mini-projet de **Cloud Computing** – 3ᵉ année E-business – M. Kais LOUKIL
Équipe : `Mohamed Elleuch`, `Ayoub Abdelhedi`
**🎬 Vidéo de démonstration :** https://drive.google.com/file/d/166frBpUf_o4pAIeu2-inryzGSP9rPzES/view?usp=sharing

Prototype d'architecture microservices conteneurisée pour une PME tunisienne de vente en ligne
de produits artisanaux (cosmétiques naturels, huiles essentielles, savons).

---

## 1. Architecture

```
                        Navigateur (client / administrateur)
                                      │  http://localhost:8080
                    ┌─────────────────▼──────────────────┐
  réseau "public"   │  gateway (Nginx) : front-end +      │       Grafana :3001 ──┐
                    │  API Gateway + limitation de débit  │                       │
                    └───┬──────────┬──────────┬──────────┬┘                       │
  réseau "backend"      │          │          │          │      Prometheus :9090 ─┤ (scrape /metrics)
              ┌─────────▼─┐  ┌─────▼─────┐ ┌──▼─────────┐ ┌▼──────────┐           │
              │ catalogue │◄─┤  orders   ├►│notifications│ │ analytics │◄──────────┘
              │  Flask    │  │  Flask    │ │ Node/Express│ │  Flask    │
              └─────┬─────┘  └─────┬─────┘ └──────┬──────┘ └─────┬─────┘
  réseau "data"     │              │              │              │
  (isolé)    ┌──────▼──────┐ ┌─────▼──────┐ ┌─────▼──────┐  ┌────▼─────┐
             │ PostgreSQL  │ │ PostgreSQL │ │  MongoDB   │  │  SQLite  │
             │catalogue-db │ │ orders-db  │ │notifications│ │ (volume) │
             └──────▲──────┘ └─────▲──────┘ └────────────┘  └──────────┘
                    └── backup (pg_dump automatique → ./backups) ──┘
```

| Service | Technologie | Base de données | Rôle | Endpoints principaux |
|---|---|---|---|---|
| **catalogue** | Python Flask | PostgreSQL 16 | Produits et stock | `GET /products`, `POST /products/<id>/reserve` |
| **orders** | Python Flask | PostgreSQL 16 | Commandes (orchestration Saga) | `POST /orders`, `GET /orders`, `PATCH /orders/<id>/status` |
| **notifications** | Node.js Express | MongoDB 7 | E-mails / SMS (simulés) | `POST /notify`, `GET /notifications` |
| **analytics** *(bonus)* | Python Flask | SQLite | KPI et segmentation clients | `GET /analytics/summary`, `GET /analytics/customers` |
| **gateway** | Nginx | – | Front-end + reverse proxy | `/`, `/admin.html`, `/api/<service>/...` |
| **prometheus / grafana** *(bonus)* | – | volumes | Supervision | `:9090`, `:3001` |
| **backup** *(bonus)* | postgres:16-alpine | `./backups` | Sauvegardes automatiques | – |

**Parcours d'une commande** (`POST /api/orders/orders`) :
1. `orders` lit le prix officiel dans `catalogue` (le client ne peut pas imposer son prix) ;
2. `orders` réserve le stock de façon atomique (`POST /products/<id>/reserve`) ; en cas d'échec, il libère ce qui a déjà été réservé (**compensation, pattern Saga**) ;
3. la commande est enregistrée dans `orders-db` ;
4. `orders` appelle `notifications` (`POST /notify`). Si ce service est en panne, la commande reste valide (`notification_status = FAILED`) : **dégradation gracieuse** ;
5. si le stock passe sous le seuil, `catalogue` envoie lui-même une alerte `LOW_STOCK` à `notifications`.

Toutes les requêtes portent un en-tête **`X-Request-ID`** propagé d'un service à l'autre : on peut suivre une commande dans les logs de tous les conteneurs.

---

## 2. Démarrage rapide

Prérequis : **Docker Desktop** (Windows/macOS) ou Docker Engine + Compose v2.

```bash
git clone https://github.com/<VOTRE-COMPTE>/artisantn-cloud.git
cd artisantn-cloud
cp .env.example .env          # optionnel : personnaliser mots de passe et ports
docker compose up -d          # construit les images puis lance les 11 conteneurs
docker compose ps             # tous les services doivent être "running" / "healthy"
```

| URL | Contenu |
|---|---|
| http://localhost:8080 | Boutique en ligne |
| http://localhost:8080/admin.html | Tableau de bord (KPI, commandes, notifications, état des services) |
| http://localhost:3001 | Grafana (tableau de bord « ArtisanTN », login admin/admin) |
| http://localhost:9090/targets | Prometheus : toutes les cibles doivent être UP |

Le premier lancement prend 2 à 5 minutes (téléchargement des images). Clé API admin par défaut : `changeme-admin-key`.

### Tester
```bash
./scripts/smoke-test.sh                 # Linux / macOS / Git Bash
./scripts/demo-traffic.sh 30            # génère 30 commandes pour la démo
```
```powershell
powershell -ExecutionPolicy Bypass -File scripts\smoke-test.ps1      # Windows
powershell -ExecutionPolicy Bypass -File scripts\demo-traffic.ps1 -N 30
```

### Exemples d'appels API
```bash
curl http://localhost:8080/api/catalogue/products
curl -X POST http://localhost:8080/api/orders/orders -H "Content-Type: application/json" \
  -d '{"customer":{"name":"Amira","email":"amira@exemple.tn","city":"Sfax"},"items":[{"product_id":1,"quantity":2}]}'
curl http://localhost:8080/api/notifications/notifications
curl http://localhost:8080/api/orders/health/dependencies      # preuve de communication inter-services
curl http://localhost:8080/api/analytics/analytics/summary
```

---

## 3. Fonctionnalités avancées (bonus)

| Bonus demandé / ajouté | Où le voir |
|---|---|
| **Bonus 1** – PostgreSQL **et** MongoDB conteneurisés | `catalogue-db`, `orders-db`, `notifications-db` |
| **Bonus 2** – volumes persistants | 6 volumes nommés + `./backups` (`docker volume ls`) |
| **Bonus 2** – variables d'environnement | `.env.example`, `environment:` dans `docker-compose.yml` |
| **Bonus 2** – réseaux personnalisés | `public`, `backend`, `data` (`data` est `internal` : pas d'accès Internet) |
| **Bonus 3** – CI/CD GitHub Actions | `.github/workflows/ci.yml` : tests unitaires → build des images → test de bout en bout |
| Supervision Prometheus + Grafana | http://localhost:3001 |
| Scalabilité horizontale | `docker compose up -d --scale catalogue=3 --scale orders=2` |
| Sauvegardes automatiques + restauration | service `backup`, `scripts/backup-now.sh`, `scripts/restore.sh` |
| Service Analytics (données clients) | http://localhost:8080/admin.html |
| Healthchecks, `depends_on: service_healthy`, redémarrage auto | `docker compose ps` |
| Sécurité | utilisateurs non-root, clé API admin, `/metrics` bloqué côté public, rate limiting, en-têtes HTTP |
| Limites CPU/RAM et rotation des logs | `deploy.resources.limits`, `logging.options` |
| 34 tests unitaires | `services/*/tests`, `services/notifications/test` |

### Démontrer la scalabilité
```bash
docker compose up -d --scale catalogue=3
for i in 1 2 3 4 5 6; do curl -s -D - -o /dev/null http://localhost:8080/api/catalogue/health | grep X-Served-By; done
```
Les réponses viennent de conteneurs différents ; Prometheus les découvre automatiquement (`/targets`).

### Démontrer la tolérance aux pannes
```bash
docker compose stop notifications       # on « casse » un service
# passer une commande dans la boutique : elle est acceptée, notification = FAILED
docker compose start notifications
```

---

## 4. Partie 3 – application Docker simple

```bash
cd partie3-app
docker build -t mon-app .
docker run -p 8000:8000 mon-app
# http://localhost:8000
```

## 5. Commandes utiles

```bash
docker compose logs -f orders catalogue notifications   # communication en direct
docker compose logs | grep <X-Request-ID>              # suivre une requête de bout en bout
docker compose down          # arrêter (les données sont conservées dans les volumes)
docker compose down -v       # arrêter ET effacer les données
```

## 6. Structure du dépôt

```
artisantn-cloud/
├── docker-compose.yml          orchestration des 11 conteneurs
├── .env.example                variables d'environnement
├── .github/workflows/ci.yml    pipeline CI/CD
├── gateway/                    Nginx : nginx.conf + front-end (html/)
├── services/
│   ├── catalogue/              Flask + PostgreSQL  (Dockerfile, app.py, tests/)
│   ├── orders/                 Flask + PostgreSQL  (Dockerfile, app.py, clients.py, tests/)
│   ├── notifications/          Node.js + MongoDB   (Dockerfile, src/, test/)
│   └── analytics/              Flask + SQLite      (Dockerfile, app.py, tests/)
├── monitoring/                 prometheus.yml + provisioning Grafana
├── partie3-app/                application de la partie 3
├── scripts/                    smoke-test, demo-traffic, backup-now, restore
└── docs/                       rapport, schémas, script de la vidéo, captures à faire
```
