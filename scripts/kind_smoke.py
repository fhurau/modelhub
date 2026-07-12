"""Smoke test run inside the api pod on the kind cluster:
train a model, promote it to production, then verify /health and one /predict.
"""

import os
import subprocess
import sys

import httpx

API = "http://localhost:8000"
ADMIN = {"X-API-Key": os.environ.get("MODELHUB_ADMIN_API_KEY", "kind-smoke-admin-key")}


def main() -> None:
    print("training initial model...")
    subprocess.run(
        [sys.executable, "training/train.py", "--n-samples", "5000"], check=True, cwd="/app"
    )

    with httpx.Client(timeout=60) as client:
        models = client.get(f"{API}/models").json()
        staging = next(m for m in models if m["status"] == "staging")
        for _ in range(2):  # staging -> canary -> production
            resp = client.post(f"{API}/admin/models/{staging['id']}/promote", headers=ADMIN)
            resp.raise_for_status()
            print(f"promoted to {resp.json()['status']}")

        health = client.get(f"{API}/health")
        assert health.status_code == 200, f"/health failed: {health.text}"
        print(f"/health: {health.json()}")

        predict = client.post(
            f"{API}/predict",
            json={
                "user_features": {
                    "user_avg_session_min": 22.5,
                    "user_recipes_per_week": 6.0,
                    "user_cuisine_match": 0.7,
                },
                "recipe_features": {
                    "recipe_num_ingredients": 9.0,
                    "recipe_prep_minutes": 25.0,
                    "recipe_popularity": 0.6,
                },
            },
        )
        assert predict.status_code == 200, f"/predict failed: {predict.text}"
        body = predict.json()
        assert body["variant"] == "production" and body["model_version"]
        print(f"/predict: score={body['score']:.4f} model={body['model_version']} ok")

    print("smoke test passed")


if __name__ == "__main__":
    main()
