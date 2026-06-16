#!/bin/bash
# First-time SSL certificate setup with Let's Encrypt
# Run this ONCE on the server after DNS is pointed to Hetzner IP
#
# Usage: ./scripts/init-ssl.sh domain1.com domain2.com email@example.com

set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "Usage: $0 <domain1> [domain2] [domain3] <email>"
  echo "Example: $0 api.infinitybiolabs.com dashboard.infinitybiolabs.com admin@infinitybio.com"
  exit 1
fi

# Last argument is the email
ARGS=("$@")
EMAIL="${ARGS[-1]}"
DOMAINS=("${ARGS[@]:0:${#ARGS[@]}-1}")

echo "Domains: ${DOMAINS[*]}"
echo "Email: $EMAIL"
echo ""

COMPOSE_FILE="docker-compose.prod.yml"
ENV_FILE=".env.prod"

# Step 1: Start a temporary nginx for ACME challenge (HTTP only)
echo "[1/4] Starting temporary nginx for ACME challenge..."
docker run -d --name nginx-acme \
  -p 80:80 \
  -v certbot-webroot:/var/www/certbot \
  nginx:1.27-alpine \
  sh -c 'mkdir -p /var/www/certbot && echo "server { listen 80; location /.well-known/acme-challenge/ { root /var/www/certbot; } location / { return 200 \"SSL init\"; } }" > /etc/nginx/conf.d/default.conf && nginx -g "daemon off;"'

# Wait for nginx to be ready
sleep 3

# Step 2: Request certificates for each domain
echo "[2/4] Requesting SSL certificates..."
for DOMAIN in "${DOMAINS[@]}"; do
  echo "  -> Requesting cert for $DOMAIN"
  docker run --rm \
    -v certbot-webroot:/var/www/certbot \
    -v certbot-certs:/etc/letsencrypt \
    certbot/certbot:latest \
    certonly --webroot -w /var/www/certbot \
    --email "$EMAIL" --agree-tos --no-eff-email \
    -d "$DOMAIN"
done

# Step 3: Cleanup temporary nginx
echo "[3/4] Cleaning up temporary nginx..."
docker stop nginx-acme 2>/dev/null || true
docker rm nginx-acme 2>/dev/null || true

# Step 4: Verify certificates
echo "[4/4] Verifying certificates..."
for DOMAIN in "${DOMAINS[@]}"; do
  if docker run --rm -v certbot-certs:/etc/letsencrypt certbot/certbot:latest certificates 2>/dev/null | grep -q "$DOMAIN"; then
    echo "  [OK] $DOMAIN"
  else
    echo "  [!!] $DOMAIN - certificate may not have been issued"
  fi
done

echo ""
echo "SSL certificates obtained! Now start the full stack:"
echo "  docker compose -f $COMPOSE_FILE --env-file $ENV_FILE up -d"
echo ""
echo "To renew certificates later:"
echo "  docker compose -f $COMPOSE_FILE run --rm certbot renew"
