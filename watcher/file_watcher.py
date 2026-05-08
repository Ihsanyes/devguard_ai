from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

from agent.config import Settings
from watcher.event_handler import DebouncedEventHandler


class ProjectFileWatcher:
    def __init__(self, settings: Settings, callback: Callable[[Path, str], object]) -> None:
        self.settings = settings
        self.callback = callback

    def start(self) -> None:
        try:
            from watchdog.observers import Observer
        except ImportError as exc:
            raise RuntimeError(
                "watchdog is not installed. Run `pip install -r requirements.txt`."
            ) from exc

        observer = Observer()
        handler = DebouncedEventHandler(self.settings, self.callback)
        observer.schedule(handler, str(self.settings.project_root), recursive=True)
        observer.start()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            observer.stop()
        observer.join()

