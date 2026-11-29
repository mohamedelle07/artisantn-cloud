"""Partie 3 - premiere application conteneurisee (API Flask).

    docker build -t mon-app .
    docker run -p 8000:8000 mon-app
    -> http://localhost:8000
"""
import os
import platform
import socket
from datetime import datetime, timezone

from flask import Flask, jsonify

app = Flask(__name__)
STARTED = datetime.now(timezone.utc)

PRODUITS = [
    {"id": 1, "nom": "Savon à l'huile d'olive", "prix": 8.5},
    {"id": 2, "nom": "Huile essentielle de néroli", "prix": 45.0},
    {"id": 3, "nom": "Eau de rose distillée", "prix": 14.5},
]

PAGE = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="UTF-8"><title>mon-app – ArtisanTN</title>
<style>
 body{{font-family:system-ui,sans-serif;background:#f6f0e6;color:#2b2620;display:grid;place-items:center;min-height:100vh;margin:0}}
 .box{{background:#fffaf2;border:1px solid #e6dccb;border-radius:16px;padding:32px 40px;max-width:560px;box-shadow:0 6px 20px rgba(0,0,0,.06)}}
 h1{{font-family:Georgia,serif;color:#3a4522;margin-top:0}} code{{background:#efe5d3;padding:2px 6px;border-radius:4px}}
 li{{margin:4px 0}}
</style></head>
<body><div class="box">
 <h1>🐳 Bonjour depuis un conteneur Docker !</h1>
 <p>Application Flask conteneurisée – mini-projet Cloud Computing.</p>
 <ul>
  <li>Conteneur (hostname) : <code>{host}</code></li>
  <li>Python : <code>{py}</code> sur <code>{os_}</code></li>
  <li>Démarré le : <code>{started}</code></li>
 </ul>
 <p>API : <a href="/api/produits">/api/produits</a> · <a href="/health">/health</a></p>
</div></body></html>"""


@app.get("/")
def home():
    return PAGE.format(host=socket.gethostname(), py=platform.python_version(),
                       os_=platform.system(), started=STARTED.strftime("%d/%m/%Y %H:%M:%S UTC"))


@app.get("/api/produits")
def produits():
    return jsonify(PRODUITS)


@app.get("/health")
def health():
    return jsonify(status="ok", container=socket.gethostname(),
                   uptime_seconds=int((datetime.now(timezone.utc) - STARTED).total_seconds()))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
