#!/usr/bin/env bash
# One-command demo: brings the stack up, trains real models, promotes them,
# serves real traffic (batched + canary-split), injects drift, and shows the
# drift monitor catching it. Requires Docker only — no cloud account, no keys.
set -euo pipefail
cd "$(dirname "$0")"

COMPOSE="docker compose -f docker/docker-compose.yml"

echo ">>> starting the stack (api, postgres, redis, prometheus, grafana)"
$COMPOSE up -d --build

echo ">>> waiting for the API to answer"
for i in $(seq 1 60); do
  if $COMPOSE exec -T api python -c "import httpx; httpx.get('http://localhost:8000/health', timeout=2)" 2>/dev/null; then
    break
  fi
  sleep 2
done

$COMPOSE exec -T api python scripts/demo_flow.py

echo
echo ">>> demo complete. Stack is still running; stop it with:"
echo "    $COMPOSE down"
