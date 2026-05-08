from __future__ import annotations

from pathlib import Path

from agent.config import Settings
from core.file_utils import discover_source_files, read_text_limited, relative_to_root
from memory.vector_store import VectorStore


class RagPipeline:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.store = VectorStore(settings.project_root / ".chroma")

    def index_project(self) -> bool:
        if not self.store.connect():
            return False
        files = discover_source_files(
            self.settings.project_root,
            self.settings.source_extensions,
            self.settings.ignored_dirs,
        )
        ids: list[str] = []
        documents: list[str] = []
        metadatas: list[dict[str, str]] = []
        for path in files:
            ids.append(relative_to_root(path, self.settings.project_root))
            documents.append(read_text_limited(path, self.settings.max_file_bytes))
            metadatas.append({"path": relative_to_root(path, self.settings.project_root)})
        if ids:
            self.store.upsert(ids, documents, metadatas)
        return True

    def related_context(self, query: str, n_results: int = 5) -> list[dict[str, str]]:
        return self.store.query(query, n_results=n_results)

