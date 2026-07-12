"""Micro-batcher edge cases: timing, ordering, partial batches, error propagation."""

import asyncio

import pytest

from modelhub.serving.micro_batcher import MicroBatcher


async def double_all(items: list[int]) -> list[int]:
    return [x * 2 for x in items]


async def test_single_request_flushed_by_timeout() -> None:
    batcher = MicroBatcher(double_all, max_batch_size=32, max_wait_ms=5)
    batcher.start()
    try:
        result = await batcher.submit(21)
        assert result.value == 42
        assert result.batch_size == 1
    finally:
        await batcher.stop()


async def test_full_batch_flushes_before_timeout() -> None:
    # With a batch-size trigger and an absurdly long window, only a size-based
    # flush lets this finish quickly.
    batcher = MicroBatcher(double_all, max_batch_size=4, max_wait_ms=60_000)
    batcher.start()
    try:
        results = await asyncio.wait_for(
            asyncio.gather(*(batcher.submit(i) for i in range(4))), timeout=5
        )
        assert [r.value for r in results] == [0, 2, 4, 6]
        assert all(r.batch_size == 4 for r in results)
    finally:
        await batcher.stop()


async def test_partial_batch_flushed_by_timeout() -> None:
    batcher = MicroBatcher(double_all, max_batch_size=100, max_wait_ms=20)
    batcher.start()
    try:
        results = await asyncio.gather(*(batcher.submit(i) for i in range(3)))
        assert [r.value for r in results] == [0, 2, 4]
        assert all(r.batch_size == 3 for r in results)
    finally:
        await batcher.stop()


async def test_results_map_back_to_their_callers() -> None:
    batcher = MicroBatcher(double_all, max_batch_size=8, max_wait_ms=10)
    batcher.start()
    try:
        results = await asyncio.gather(*(batcher.submit(i) for i in range(20)))
        assert [r.value for r in results] == [i * 2 for i in range(20)]
    finally:
        await batcher.stop()


async def test_batch_size_never_exceeds_max() -> None:
    batcher = MicroBatcher(double_all, max_batch_size=4, max_wait_ms=50)
    batcher.start()
    try:
        results = await asyncio.gather(*(batcher.submit(i) for i in range(10)))
        assert all(r.batch_size <= 4 for r in results)
        assert sum({id(r): r.batch_size for r in results}.values()) >= 10  # everyone served
    finally:
        await batcher.stop()


async def test_predict_error_propagates_to_every_caller() -> None:
    async def explode(items: list[int]) -> list[int]:
        raise ValueError("model exploded")

    batcher = MicroBatcher(explode, max_batch_size=4, max_wait_ms=5)
    batcher.start()
    try:
        results = await asyncio.gather(
            *(batcher.submit(i) for i in range(3)), return_exceptions=True
        )
        assert len(results) == 3
        assert all(isinstance(r, ValueError) for r in results)
    finally:
        await batcher.stop()


async def test_mismatched_result_length_is_an_error() -> None:
    async def short_changed(items: list[int]) -> list[int]:
        return items[:-1]

    batcher = MicroBatcher(short_changed, max_batch_size=4, max_wait_ms=5)
    batcher.start()
    try:
        results = await asyncio.gather(
            *(batcher.submit(i) for i in range(2)), return_exceptions=True
        )
        assert all(isinstance(r, RuntimeError) for r in results)
    finally:
        await batcher.stop()


async def test_submit_without_start_raises() -> None:
    batcher: MicroBatcher[int, int] = MicroBatcher(double_all)
    with pytest.raises(RuntimeError, match="not running"):
        await batcher.submit(1)


async def test_stop_rejects_queued_waiters() -> None:
    started = asyncio.Event()

    async def slow(items: list[int]) -> list[int]:
        started.set()
        await asyncio.sleep(10)
        return items

    batcher = MicroBatcher(slow, max_batch_size=1, max_wait_ms=1)
    batcher.start()
    task = asyncio.create_task(batcher.submit(1))
    await started.wait()
    await batcher.stop()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_invalid_config_rejected() -> None:
    with pytest.raises(ValueError):
        MicroBatcher(double_all, max_batch_size=0)
    with pytest.raises(ValueError):
        MicroBatcher(double_all, max_wait_ms=-1)
