#!/bin/bash
# Deploy/update production stack on Hetzner
# Usage: ./scripts/deploy.sh [service]
# Examples:
#   ./scripts/deploy.sh           # Deploy all services
#   ./scripts/deploy.sh storefront # Deploy only storefront

set -euo pipefail

COMPOSE_FILE="docker-compose.prod.yml"
SERVICE="${1:-}"

echo "[$(date)] Starting deployment..."

# Pull latest images
if [ -n "$SERVICE" ]; then
  echo "Pulling image for: $SERVICE"
  docker compose -f "$COMPOSE_FILE" pull "$SERVICE"
else
  echo "Pulling all images..."
  docker compose -f "$COMPOSE_FILE" pull
fi

# Restart with zero-downtime for the target service
if [ -n "$SERVICE" ]; then
  echo "Restarting: $SERVICE"
  docker compose -f "$COMPOSE_FILE" up -d --no-deps "$SERVICE"
else
  echo "Restarting all services..."
  docker compose -f "$COMPOSE_FILE" up -d
fi

# Cleanup old images
docker image prune -f

echo "[$(date)] Deployment complete."
docker compose -f "$COMPOSE_FILE" ps
