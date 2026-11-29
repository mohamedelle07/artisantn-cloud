# Partie 3 : premiere application conteneurisee
# 1) image de base officielle et legere
FROM python:3.12-slim

# 2) dossier de travail dans le conteneur
WORKDIR /app

# 3) installation des dependances (couche mise en cache)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 4) copie du code source
COPY app.py .

# 5) utilisateur non-root
RUN useradd --uid 1001 appuser
USER appuser

# 6) port expose et commande de demarrage
EXPOSE 8000
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "app:app"]
