# ---- API Gateway + front-end (Nginx) ----
FROM nginx:1.27-alpine

# Remplace la configuration par defaut par celle de la passerelle
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY html/ /usr/share/nginx/html/

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=3s --retries=3 \
  CMD wget -qO- http://127.0.0.1/gateway/health > /dev/null || exit 1
