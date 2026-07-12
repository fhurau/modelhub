"""In-process request micro-batching.

Concurrent callers submit single items; a background loop collects them into
batches (flushed at `max_batch_size` or after `max_wait_ms`, whichever comes
first) and runs one batched predict call. Each caller's future is resolved
individually, so callers are unaware of the batching — the same dynamic
batching strategy production inference servers (e.g. NVIDIA Triton) use,
implemented in plain asyncio.
"""

import asyncio
import contextlib
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class BatchedResult[TOut]:
    value: TOut
    batch_size: int


class MicroBatcher[TIn, TOut]:
    def __init__(
        self,
        predict_fn: Callable[[list[TIn]], Awaitable[Sequence[TOut]]],
        max_batch_size: int = 32,
        max_wait_ms: float = 10.0,
    ) -> None:
        if max_batch_size < 1:
            raise ValueError("max_batch_size must be >= 1")
        if max_wait_ms < 0:
            raise ValueError("max_wait_ms must be >= 0")
        self._predict_fn = predict_fn
        self._max_batch_size = max_batch_size
        self._max_wait_s = max_wait_ms / 1000.0
        self._queue: asyncio.Queue[tuple[TIn, asyncio.Future[BatchedResult[TOut]]]] = (
            asyncio.Queue()
        )
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.get_running_loop().create_task(self._run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        while not self._queue.empty():
            _, future = self._queue.get_nowait()
            if not future.done():
                future.set_exception(RuntimeError("micro-batcher stopped"))

    async def submit(self, item: TIn) -> BatchedResult[TOut]:
        """Enqueue one item and wait for its slice of the batched result."""
        if self._task is None:
            raise RuntimeError("micro-batcher is not running; call start() first")
        future: asyncio.Future[BatchedResult[TOut]] = asyncio.get_running_loop().create_future()
        await self._queue.put((item, future))
        return await future

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            batch = [await self._queue.get()]  # block until there is work
            deadline = loop.time() + self._max_wait_s
            while len(batch) < self._max_batch_size:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    break
                try:
                    batch.append(await asyncio.wait_for(self._queue.get(), remaining))
                except TimeoutError:
                    break
            await self._flush(batch)

    async def _flush(self, batch: list[tuple[TIn, asyncio.Future[BatchedResult[TOut]]]]) -> None:
        inputs = [item for item, _ in batch]
        try:
            results = await self._predict_fn(inputs)
            if len(results) != len(inputs):
                raise RuntimeError(
                    f"predict_fn returned {len(results)} results for {len(inputs)} inputs"
                )
        except asyncio.CancelledError:  # batcher stopped mid-flight: cancel the waiters too
            for _, future in batch:
                if not future.done():
                    future.cancel()
            raise
        except Exception as exc:  # resolve every waiter; never leave a caller hanging
            for _, future in batch:
                if not future.done():
                    future.set_exception(exc)
            return
        for (_, future), result in zip(batch, results, strict=True):
            if not future.done():
                future.set_result(BatchedResult(value=result, batch_size=len(batch)))
