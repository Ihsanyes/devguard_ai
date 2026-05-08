from __future__ import annotations

from pathlib import Path
from typing import Iterable

DEFAULT_SOURCE_EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
}

DEFAULT_IGNORED_DIRS = {
    ".chroma",
    ".git",
    ".hg",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    ".devguard",
    "__pycache__",
    "build",
    "cache_workspace",
    "coverage",
    "dist",
    "logs",
    "node_modules",
    "venv",
}


def is_ignored(path: Path, root: Path, ignored_dirs: Iterable[str]) -> bool:
    try:
        parts = path.resolve().relative_to(root.resolve()).parts
    except ValueError:
        parts = path.parts
    ignored = set(ignored_dirs)
    return any(part in ignored for part in parts)


def should_analyze_path(
    path: Path,
    root: Path,
    source_extensions: Iterable[str],
    ignored_dirs: Iterable[str],
) -> bool:
    if is_ignored(path, root, ignored_dirs):
        return False
    return path.suffix.lower() in set(source_extensions)


def read_text_limited(path: Path, max_bytes: int) -> str:
    data = path.read_bytes()[:max_bytes]
    return data.decode("utf-8", errors="replace")


def relative_to_root(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)


def is_test_file(path: Path) -> bool:
    lowered_parts = {part.lower() for part in path.parts}
    lowered_name = path.name.lower()
    return (
        bool(lowered_parts & {"test", "tests", "__tests__"})
        or lowered_name.startswith("test_")
        or ".test." in lowered_name
        or ".spec." in lowered_name
    )


def discover_source_files(
    root: Path,
    source_extensions: Iterable[str],
    ignored_dirs: Iterable[str],
) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*"):
        if path.is_file() and should_analyze_path(path, root, source_extensions, ignored_dirs):
            files.append(path)
    return sorted(files)
