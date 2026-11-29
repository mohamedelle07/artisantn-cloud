# Captures d'écran à insérer dans le rapport

Chaque emplacement « [ CAPTURE À INSÉRER ] » du rapport Word correspond à une ligne ci-dessous.
Dans Word : cliquer dans le cadre, supprimer le texte, Insertion > Images. Ensuite Fichier > Exporter > PDF.

| # | Partie | Capture | Comment l'obtenir |
|---|---|---|---|
| 1 | 2.1 | Docker Desktop | Docker Desktop ouvert, « Engine running » |
| 2 | 2.2 | `docker --version` + `docker run hello-world` | Terminal |
| 3 | 2.3 | Dépôt GitHub | Page d'accueil du dépôt après `git push` |
| 4 | 3 | `docker build -t mon-app .` | Dans `partie3-app/` |
| 5 | 3 | App sur http://localhost:8000 | Après `docker run -p 8000:8000 mon-app` |
| 6 | 4.4 | `docker compose ps` | Les 11 conteneurs « Up (healthy) » |
| 7 | 4.4 | Docker Desktop, groupe artisantn | Onglet Containers |
| 8 | 4.4 | Boutique | Après une commande réussie (message vert) |
| 9 | 4.4 | Tableau de bord | http://localhost:8080/admin.html après `scripts/demo-traffic` |
| 10 | 4.4 | Communication entre microservices | `docker compose logs -f orders catalogue notifications` pendant une commande, ou /api/orders/health/dependencies |
| 11 | 5.3 | GitHub Actions vert | Onglet Actions du dépôt |
| 12 | 5.4 | Grafana | http://localhost:3001 |
| 13 | 6 | Test de bout en bout | `./scripts/smoke-test.sh` ou `scripts\smoke-test.ps1` |

Pensez aussi à remplacer dans le rapport et le README : noms des membres, `<votre-compte>` (lien GitHub), lien de la vidéo.
