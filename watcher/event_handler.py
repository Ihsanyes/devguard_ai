from __future__ import annotations

from pathlib import Path
from threading import Lock, Timer
from typing import Callable

from agent.config import Settings
from core.file_utils import should_analyze_path

try:
    from watchdog.events import FileSystemEvent, FileSystemEventHandler
except ImportError:  # pragma: no cover - exercised only when watchdog is missing
    FileSystemEvent = object  # type: ignore[assignment]

    class FileSystemEventHandler:  # type: ignore[no-redef]
        pass


AnalyzeCallback = Callable[[Path, str], object]


class DebouncedEventHandler(FileSystemEventHandler):
    def __init__(self, settings: Settings, callback: AnalyzeCallback) -> None:
        super().__init__()
        self.settings = settings
        self.callback = callback
        self._timers: dict[Path, Timer] = {}
        self._lock = Lock()

    def on_created(self, event: FileSystemEvent) -> None:
        self._queue(event, "created")

    def on_modified(self, event: FileSystemEvent) -> None:
        self._queue(event, "modified")

    def on_deleted(self, event: FileSystemEvent) -> None:
        self._queue(event, "deleted")

    def _queue(self, event: FileSystemEvent, event_type: str) -> None:
        if getattr(event, "is_directory", False):
            return

        path = Path(str(getattr(event, "src_path", "")))
        if event_type != "deleted" and not should_analyze_path(
            path,
            self.settings.project_root,
            self.settings.source_extensions,
            self.settings.ignored_dirs,
        ):
            return

        with self._lock:
            previous = self._timers.pop(path, None)
            if previous:
                previous.cancel()
            timer = Timer(self.settings.debounce_seconds, self._run, args=(path, event_type))
            timer.daemon = True
            self._timers[path] = timer
            timer.start()

    def _run(self, path: Path, event_type: str) -> None:
        with self._lock:
            self._timers.pop(path, None)
        try:
            self.callback(path, event_type)
        except Exception:
            return
