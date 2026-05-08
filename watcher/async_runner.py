from __future__ import annotations

import asyncio
from concurrent.futures import Future
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Awaitable, Callable


AsyncAnalyzeCallback = Callable[[Path, str], Awaitable[object]]
ErrorCallback = Callable[[BaseException], None]


class AsyncAnalysisRunner:
    def __init__(
        self,
        callback: AsyncAnalyzeCallback,
        max_concurrency: int = 4,
        on_error: ErrorCallback | None = None,
    ) -> None:
        self.callback = callback
        self.max_concurrency = max(1, max_concurrency)
        self.on_error = on_error
        self._loop: asyncio.AbstractEventLoop | None = None
        self._semaphore: asyncio.Semaphore | None = None
        self._thread: Thread | None = None
        self._ready = Event()
        self._lock = Lock()
        self._closed = False

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._closed = False
            self._ready.clear()
            self._thread = Thread(target=self._run_loop, name="devguard-analysis-loop", daemon=True)
            self._thread.start()
        self._ready.wait(timeout=5)

    def submit(self, path: Path, event_type: str) -> Future[object] | None:
        if not self._ready.is_set():
            self.start()
        if self._loop is None or self._closed:
            return None

        future = asyncio.run_coroutine_threadsafe(
            self._run_with_limit(path, event_type),
            self._loop,
        )
        future.add_done_callback(self._handle_done)
        return future

    def stop(self) -> None:
        with self._lock:
            self._closed = True
            loop = self._loop
            thread = self._thread
        if loop and loop.is_running():
            loop.call_soon_threadsafe(loop.stop)
        if thread and thread.is_alive():
            thread.join(timeout=5)

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._semaphore = asyncio.Semaphore(self.max_concurrency)
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            pending = asyncio.all_tasks(loop)
            for task in pending:
                task.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.close()
            self._ready.clear()

    async def _run_with_limit(self, path: Path, event_type: str) -> object:
        if self._semaphore is None:
            raise RuntimeError("analysis runner is not started")
        async with self._semaphore:
            return await self.callback(path, event_type)

    def _handle_done(self, future: Future[object]) -> None:
        try:
            future.result()
        except BaseException as exc:
            if self.on_error:
                self.on_error(exc)

