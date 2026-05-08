from __future__ import annotations

from pathlib import Path
from typing import Awaitable, Callable

from agent.config import Settings
from watcher.async_runner import AsyncAnalysisRunner
from watcher.event_handler import DebouncedEventHandler


class ProjectFileWatcher:
    def __init__(
        self,
        settings: Settings,
        callback: Callable[[Path, str], Awaitable[object]],
    ) -> None:
        self.settings = settings
        self.callback = callback

    def start(self) -> None:
        try:
            from watchdog.observers import Observer
        except ImportError as exc:
            raise RuntimeError(
                "watchdog is not installed. Run `pip install -r requirements.txt`."
            ) from exc

        runner = AsyncAnalysisRunner(
            self.callback,
            max_concurrency=self.settings.max_concurrent_file_analyses,
        )
        runner.start()

        observer = Observer()
        handler = DebouncedEventHandler(self.settings, runner.submit)
        observer.schedule(handler, str(self.settings.project_root), recursive=True)
        observer.start()
        try:
            while observer.is_alive():
                observer.join(timeout=1)
        except KeyboardInterrupt:
            observer.stop()
        finally:
            observer.join()
            runner.stop()
