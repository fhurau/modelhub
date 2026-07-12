#!/usr/bin/env bash
# Stand the full ModelHub stack up on a local kind (Kubernetes-in-Docker)
# cluster and smoke test it. This is the cloud-readiness proof: the same
# containers that would run on ECS run on a real (throwaway, local) Kubernetes
# cluster, with zero cloud account involved.
#
# Requirements: docker, kind, kubectl. Never a runtime requirement — local dev
# is `docker compose up`.
set -euo pipefail
cd "$(dirname "$0")/.."

CLUSTER=modelhub
IMAGE=modelhub-api:kind

if ! kind get clusters 2>/dev/null | grep -qx "$CLUSTER"; then
  echo ">>> creating kind cluster '$CLUSTER'"
  kind create cluster --name "$CLUSTER" --wait 120s
fi

echo ">>> building and loading API image"
docker build -f docker/Dockerfile -t "$IMAGE" .
kind load docker-image "$IMAGE" --name "$CLUSTER"

echo ">>> applying manifests"
kubectl apply -f - <<'EOF'
apiVersion: v1
kind: Namespace
metadata:
  name: modelhub
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: postgres
  namespace: modelhub
spec:
  replicas: 1
  selector: { matchLabels: { app: postgres } }
  template:
    metadata: { labels: { app: postgres } }
    spec:
      containers:
        - name: postgres
          image: postgres:16-alpine
          env:
            - { name: POSTGRES_USER, value: modelhub }
            - { name: POSTGRES_PASSWORD, value: modelhub }
            - { name: POSTGRES_DB, value: modelhub }
          ports: [{ containerPort: 5432 }]
          readinessProbe:
            exec: { command: ["pg_isready", "-U", "modelhub"] }
            periodSeconds: 2
---
apiVersion: v1
kind: Service
metadata:
  name: postgres
  namespace: modelhub
spec:
  selector: { app: postgres }
  ports: [{ port: 5432 }]
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: redis
  namespace: modelhub
spec:
  replicas: 1
  selector: { matchLabels: { app: redis } }
  template:
    metadata: { labels: { app: redis } }
    spec:
      containers:
        - name: redis
          image: redis:7-alpine
          ports: [{ containerPort: 6379 }]
          readinessProbe:
            exec: { command: ["redis-cli", "ping"] }
            periodSeconds: 2
---
apiVersion: v1
kind: Service
metadata:
  name: redis
  namespace: modelhub
spec:
  selector: { app: redis }
  ports: [{ port: 6379 }]
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: api
  namespace: modelhub
spec:
  replicas: 1
  selector: { matchLabels: { app: api } }
  template:
    metadata: { labels: { app: api } }
    spec:
      containers:
        - name: api
          image: modelhub-api:kind
          imagePullPolicy: Never
          env:
            - { name: MODELHUB_DATABASE_URL, value: "postgresql+asyncpg://modelhub:modelhub@postgres:5432/modelhub" }
            - { name: MODELHUB_REDIS_URL, value: "redis://redis:6379/0" }
            - { name: MODELHUB_ARTIFACT_DIR, value: /artifacts }
            - { name: MODELHUB_ADMIN_API_KEY, value: kind-smoke-admin-key }
          ports: [{ containerPort: 8000 }]
          volumeMounts: [{ name: artifacts, mountPath: /artifacts }]
          # /metrics for readiness: /health intentionally reports 503 until a
          # production model is promoted, which happens in the smoke test
          readinessProbe:
            httpGet: { path: /metrics, port: 8000 }
            periodSeconds: 2
            failureThreshold: 60
      volumes:
        - name: artifacts
          emptyDir: {}
---
apiVersion: v1
kind: Service
metadata:
  name: api
  namespace: modelhub
spec:
  selector: { app: api }
  ports: [{ port: 8000 }]
EOF

echo ">>> waiting for rollout"
kubectl -n modelhub rollout status deploy/postgres --timeout=180s
kubectl -n modelhub rollout status deploy/redis --timeout=180s
kubectl -n modelhub rollout status deploy/api --timeout=300s

echo ">>> smoke test: train, promote, /health, /predict (inside the api pod)"
kubectl -n modelhub exec deploy/api -- python scripts/kind_smoke.py

echo ">>> kind smoke test PASSED"
