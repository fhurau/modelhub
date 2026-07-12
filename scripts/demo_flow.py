"""Scripted demo, run inside the api container by ./demo.sh.

Everything printed below comes from the actually running services — models are
really trained, requests really served, drift really computed. Nothing is
asserted blind.
"""

import asyncio
import collections
import os
import subprocess
import sys

import httpx

API = "http://localhost:8000"
ADMIN = {"X-API-Key": os.environ.get("MODELHUB_ADMIN_API_KEY", "local-dev-admin-key")}


def banner(title: str) -> None:
    print(f"\n=== {title} " + "=" * max(0, 60 - len(title)))


def train(shift: float = 0.0) -> None:
    subprocess.run(
        [sys.executable, "training/train.py", "--shift", str(shift)], check=True, cwd="/app"
    )


async def latest_model_id(client: httpx.AsyncClient, status: str) -> str:
    models = (await client.get(f"{API}/models")).json()
    matches = [m for m in models if m["status"] == status]
    if not matches:
        raise SystemExit(f"demo error: no model in status '{status}'")
    return str(matches[0]["id"])


async def promote(client: httpx.AsyncClient, model_id: str) -> dict[str, object]:
    resp = await client.post(f"{API}/admin/models/{model_id}/promote", headers=ADMIN)
    resp.raise_for_status()
    body: dict[str, object] = resp.json()
    print(f"promoted {body['name']} {body['version']} -> {body['status']}")
    return body


async def fire_predictions(
    client: httpx.AsyncClient, n: int, shift: float = 0.0, seed: int = 42
) -> list[dict[str, object]]:
    # draw live inputs from the SAME synthetic generator used for training, so
    # unshifted traffic really matches the reference distribution and shifted
    # traffic really diverges from it
    sys.path.insert(0, "/app/training")
    from generate_synthetic_data import generate_dataset
    from modelhub.features import FEATURE_NAMES, RECIPE_FEATURES, USER_FEATURES

    X, _ = generate_dataset(n_samples=n, seed=seed, shift=shift)

    def payload(row: object) -> dict[str, object]:
        features = dict(zip(FEATURE_NAMES, [float(v) for v in row], strict=True))  # type: ignore[call-overload]
        return {
            "user_features": {k: features[k] for k in USER_FEATURES},
            "recipe_features": {k: features[k] for k in RECIPE_FEATURES},
        }

    responses = await asyncio.gather(
        *(client.post(f"{API}/predict", json=payload(row)) for row in X)
    )
    failed = [r for r in responses if r.status_code != 200]
    if failed:
        raise SystemExit(f"demo error: {len(failed)} predictions failed: {failed[0].text}")
    return [r.json() for r in responses]


async def main() -> None:
    async with httpx.AsyncClient(timeout=60) as client:
        banner("1. train initial model (synthetic data)")
        train()

        banner("2. promote v1: staging -> canary -> production")
        model_id = await latest_model_id(client, "staging")
        await promote(client, model_id)
        await promote(client, model_id)

        banner("3. train a candidate model and promote it to canary (10% traffic)")
        train(shift=0.05)
        candidate_id = await latest_model_id(client, "staging")
        await promote(client, candidate_id)

        banner("4. fire 300 concurrent prediction requests")
        results = await fire_predictions(client, 300)
        variants = collections.Counter(str(r["variant"]) for r in results)
        batch_sizes = [int(r["batch_size"]) for r in results]  # type: ignore[arg-type]
        scores = [float(r["score"]) for r in results]  # type: ignore[arg-type]
        print(f"served: {len(results)} | variant split: {dict(variants)}")
        print(
            f"micro-batch sizes: max={max(batch_sizes)}, mean={sum(batch_sizes)/len(batch_sizes):.1f}"
        )
        print(f"score range: {min(scores):.3f} .. {max(scores):.3f}")

        banner("5. fire 300 deliberately drift-shifted requests")
        await fire_predictions(client, 300, shift=3.0, seed=7)
        print("shifted traffic sent (user feature distributions moved several sigma)")

        banner("6. run the drift check now (normally scheduled every 15 min)")
        await asyncio.sleep(1)  # let async prediction logging settle
        from modelhub.monitoring.drift_job import run_drift_check

        await run_drift_check()

        drift = (await client.get(f"{API}/drift")).json()
        for model in drift:
            print(f"model {model['model_name']} {model['model_version']}:")
            for m in model["metrics"]:
                flag = "DRIFTED" if m["is_drifted"] else "ok"
                print(f"  {m['feature_name']:<28} PSI={m['psi_score']:.4f}  [{flag}]")

        banner("7. health & where to look next")
        print((await client.get(f"{API}/health")).json())
        print("API docs:    http://localhost:8000/docs")
        print("Prometheus:  http://localhost:9090  (try: modelhub_batch_size_bucket)")
        print("Grafana:     http://localhost:3000")


if __name__ == "__main__":
    asyncio.run(main())
