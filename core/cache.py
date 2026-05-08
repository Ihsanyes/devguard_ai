from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from time import time
from typing import Any

from core.file_utils import relative_to_root
from core.issues import Issue

CACHE_SCHEMA_VERSION = 1
CACHE_ENGINE_VERSION = "devguard-cache-v1"


@dataclass(frozen=True, slots=True)
class AnalysisCacheSettings:
    enabled: bool = True
    path: Path | None = None


@dataclass(slots=True)
class CacheStats:
    file_checks: int = 0
    unchanged_files: int = 0
    changed_files: int = 0
    invalidations: int = 0
    stage_hits: int = 0
    stage_misses: int = 0
    stage_writes: int = 0
    errors: int = 0

    def summary(self) -> str:
        return (
            f"files checked={self.file_checks}, unchanged={self.unchanged_files}, "
            f"changed/new={self.changed_files}, stage hits={self.stage_hits}, "
            f"stage misses={self.stage_misses}, writes={self.stage_writes}, "
            f"invalidations={self.invalidations}, errors={self.errors}"
        )


class AnalysisCache:
    def __init__(self, root: Path, settings: AnalysisCacheSettings) -> None:
        self.root = root.resolve()
        self.settings = settings
        self.path = (settings.path or self.root / ".devguard" / "cache.json").resolve()
        self.stats = CacheStats()
        self._lock = RLock()
        self._data = self._load()

    @property
    def enabled(self) -> bool:
        return self.settings.enabled

    def file_hash(self, path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def issue_signature(self, issues: list[Issue]) -> str:
        payload = [issue.to_dict() for issue in issues]
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    def note_file(self, path: Path, file_hash: str) -> bool:
        if not self.enabled:
            return False
        with self._lock:
            self.stats.file_checks += 1
            key = self._key(path)
            files = self._files()
            record = files.get(key)
            if record is None:
                files[key] = self._new_record(file_hash)
                self.stats.changed_files += 1
                self._save()
                return False
            if record.get("hash") == file_hash:
                self.stats.unchanged_files += 1
                return True
            files[key] = self._new_record(file_hash)
            self.stats.changed_files += 1
            self.stats.invalidations += 1
            self._save()
            return False

    def get_stage(
        self,
        path: Path,
        file_hash: str,
        stage: str,
        signature: str,
    ) -> list[Issue] | None:
        if not self.enabled:
            return None
        with self._lock:
            record = self._ensure_record(path, file_hash)
            stage_record = record.get("stages", {}).get(stage)
            if not stage_record or stage_record.get("signature") != signature:
                self.stats.stage_misses += 1
                return None
            self.stats.stage_hits += 1
            return [
                Issue.from_dict(item, default_source=stage)
                for item in stage_record.get("issues", [])
                if isinstance(item, dict)
            ]

    def store_stage(
        self,
        path: Path,
        file_hash: str,
        stage: str,
        signature: str,
        issues: list[Issue],
    ) -> None:
        if not self.enabled:
            return
        with self._lock:
            record = self._ensure_record(path, file_hash)
            record.setdefault("stages", {})[stage] = {
                "signature": signature,
                "issues": [issue.to_dict() for issue in issues],
                "updated_at": time(),
            }
            self.stats.stage_writes += 1
            self._save()

    def invalidate_path(self, path: Path) -> None:
        if not self.enabled:
            return
        with self._lock:
            key = self._key(path)
            if self._files().pop(key, None) is not None:
                self.stats.invalidations += 1
                self._save()

    def _ensure_record(self, path: Path, file_hash: str) -> dict[str, Any]:
        key = self._key(path)
        files = self._files()
        record = files.get(key)
        if record is None:
            record = self._new_record(file_hash)
            files[key] = record
            return record
        if record.get("hash") != file_hash:
            record = self._new_record(file_hash)
            files[key] = record
            self.stats.invalidations += 1
        return record

    def _new_record(self, file_hash: str) -> dict[str, Any]:
        return {"hash": file_hash, "stages": {}, "updated_at": time()}

    def _key(self, path: Path) -> str:
        return relative_to_root(path, self.root).replace("\\", "/")

    def _files(self) -> dict[str, Any]:
        return self._data.setdefault("files", {})

    def _load(self) -> dict[str, Any]:
        if not self.enabled:
            return self._empty()
        try:
            if not self.path.exists():
                return self._empty()
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if loaded.get("schema_version") != CACHE_SCHEMA_VERSION:
                return self._empty()
            return loaded
        except (OSError, json.JSONDecodeError):
            self.stats.errors += 1
            return self._empty()

    def _save(self) -> None:
        if not self.enabled:
            return
        payload = json.dumps(self._data, indent=2, sort_keys=True)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = self.path.with_suffix(f"{self.path.suffix}.tmp")
            temp_path.write_text(payload, encoding="utf-8")
            temp_path.replace(self.path)
        except OSError:
            try:
                self.path.write_text(payload, encoding="utf-8")
            except OSError:
                self.stats.errors += 1

    def _empty(self) -> dict[str, Any]:
        return {
            "schema_version": CACHE_SCHEMA_VERSION,
            "engine_version": CACHE_ENGINE_VERSION,
            "files": {},
        }
