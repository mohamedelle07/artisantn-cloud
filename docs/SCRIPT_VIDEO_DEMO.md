# Script de la vidéo de démonstration (≈ 8 minutes)

Préparation (avant d'enregistrer) :
- `docker compose down -v` puis `docker compose up -d` : on repart d'une base propre ;
- ouvrir à l'avance : Docker Desktop, un terminal, http://localhost:8080, http://localhost:8080/admin.html, http://localhost:3001 ;
- dans le tableau de bord, saisir la clé API `changeme-admin-key` ;
- enregistrer l'écran avec OBS Studio ou la Xbox Game Bar (Win + G).

| Temps | Intervenant | À l'écran | À dire (idée) |
|---|---|---|---|
| 0:00 – 0:45 | Membre 1 | Page de garde du rapport, schéma de l'existant | Contexte d'ArtisanTN, les 4 risques majeurs, recommandation : cloud public + PaaS/DBaaS/FaaS/SaaS. |
| 0:45 – 1:45 | Membre 1 | Schéma de l'architecture microservices | 11 conteneurs, 4 microservices, une base par service, 3 réseaux, seule la passerelle est exposée. |
| 1:45 – 2:30 | Membre 2 | Terminal : `docker --version`, `docker compose ps`, Docker Desktop | Tous les conteneurs sont « healthy ». |
| 2:30 – 3:45 | Membre 2 | Boutique http://localhost:8080 | Filtrer, ajouter 2 produits au panier, commander. Montrer la référence CMD-… et le X-Request-ID en bas de page. |
| 3:45 – 4:45 | Membre 3 | Tableau de bord /admin.html | État des services, communication inter-services, KPI, commande apparue, notification envoyée. Cliquer « Expédier » → nouvelle notification. |
| 4:45 – 5:30 | Membre 3 | Terminal : `docker compose logs orders catalogue notifications \| grep <X-Request-ID>` | La même requête traverse 3 services : preuve de communication via le réseau Docker. |
| 5:30 – 6:15 | Membre 4 | Terminal : `docker compose stop notifications`, puis commande dans la boutique | La commande est acceptée (notification FAILED) : dégradation gracieuse. `docker compose start notifications`. |
| 6:15 – 7:00 | Membre 4 | `docker compose up -d --scale catalogue=3`, puis `./scripts/demo-traffic.sh 30` | Scalabilité horizontale ; X-Served-By change ; Prometheus /targets montre 3 instances. |
| 7:00 – 7:40 | Membre 4 | Grafana http://localhost:3001 | Requêtes/s, latence p95, commandes par ville : la supervision qui manquait. |
| 7:40 – 8:15 | Membre 2 | GitHub → onglet Actions | Pipeline vert : tests unitaires, build des images, test de bout en bout. |
| 8:15 – 8:45 | Membre 1 | Conclusion | Bilan et perspectives (Kubernetes, bus de messages, déploiement réel). |
