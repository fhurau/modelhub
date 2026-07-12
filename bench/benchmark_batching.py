"""Throughput benchmark: micro-batching enabled vs disabled.

Runs the same sklearn model under the same concurrency, once through the
MicroBatcher and once with a naive one-predict-per-request path, and reports
requests/second for each. No services needed: `python bench/benchmark_batching.py`.
"""

import argparse
import asyncio
import time
from collections.abc import Sequence

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from modelhub.serving.micro_batcher import MicroBatcher


def make_model() -> HistGradientBoostingRegressor:
    rng = np.random.default_rng(0)
    X = rng.normal(size=(5_000, 6))
    y = 1 / (1 + np.exp(-(X @ rng.normal(size=6))))
    return HistGradientBoostingRegressor(random_state=0).fit(X, y)


async def bench_batched(
    model: HistGradientBoostingRegressor, n_requests: int, concurrency: int
) -> float:
    async def predict_fn(batch: list[list[float]]) -> Sequence[float]:
        matrix = np.asarray(batch)
        return await asyncio.to_thread(lambda: [float(v) for v in model.predict(matrix)])

    batcher = MicroBatcher(predict_fn, max_batch_size=32, max_wait_ms=10)
    batcher.start()
    row = [0.1] * 6
    semaphore = asyncio.Semaphore(concurrency)

    async def one() -> None:
        async with semaphore:
            await batcher.submit(row)

    start = time.perf_counter()
    await asyncio.gather(*(one() for _ in range(n_requests)))
    elapsed = time.perf_counter() - start
    await batcher.stop()
    return n_requests / elapsed


async def bench_unbatched(
    model: HistGradientBoostingRegressor, n_requests: int, concurrency: int
) -> float:
    row = np.asarray([[0.1] * 6])
    semaphore = asyncio.Semaphore(concurrency)

    async def one() -> None:
        async with semaphore:
            await asyncio.to_thread(model.predict, row)

    start = time.perf_counter()
    await asyncio.gather(*(one() for _ in range(n_requests)))
    return n_requests / (time.perf_counter() - start)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=int, default=2_000)
    parser.add_argument("--concurrency", type=int, default=200)
    args = parser.parse_args()

    print("training benchmark model...")
    model = make_model()

    print(f"running {args.requests} requests at concurrency {args.concurrency}\n")
    unbatched = await bench_unbatched(model, args.requests, args.concurrency)
    batched = await bench_batched(model, args.requests, args.concurrency)

    print(f"unbatched (1 predict per request): {unbatched:>10.0f} req/s")
    print(f"micro-batched (<=32 per predict):  {batched:>10.0f} req/s")
    print(f"speedup:                            {batched / unbatched:>9.1f}x")


if __name__ == "__main__":
    asyncio.run(main())
