from __future__ import annotations

from pathlib import Path
from typing import Any


class VectorStore:
    def __init__(self, persist_dir: Path, collection_name: str = "devguard_project") -> None:
        self.persist_dir = persist_dir
        self.collection_name = collection_name
        self._collection: Any | None = None

    @property
    def available(self) -> bool:
        return self._collection is not None

    def connect(self) -> bool:
        try:
            import chromadb
        except ImportError:
            return False

        client = chromadb.PersistentClient(path=str(self.persist_dir))
        self._collection = client.get_or_create_collection(self.collection_name)
        return True

    def upsert(self, ids: list[str], documents: list[str], metadatas: list[dict[str, Any]]) -> None:
        if self._collection is None:
            return
        self._collection.upsert(ids=ids, documents=documents, metadatas=metadatas)

    def query(self, text: str, n_results: int = 5) -> list[dict[str, Any]]:
        if self._collection is None:
            return []
        results = self._collection.query(query_texts=[text], n_results=n_results)
        documents = results.get("documents", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]
        return [
            {"content": document, "metadata": metadata}
            for document, metadata in zip(documents, metadatas, strict=False)
        ]

