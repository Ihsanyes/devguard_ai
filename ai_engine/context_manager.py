from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from agent.config import Settings
from core.file_utils import discover_source_files, read_text_limited, relative_to_root

PY_IMPORT_RE = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))", re.MULTILINE)
JS_IMPORT_RE = re.compile(r"from\s+['\"](?P<path>\.{1,2}/[^'\"]+)['\"]|import\(['\"](?P<dynamic>\.{1,2}/[^'\"]+)['\"]\)")
TRACEBACK_FILE_RE = re.compile(r'File "([^"]+)", line (\d+)')


class ContextManager:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def build_context(self, changed_file: Path) -> dict[str, Any]:
        files = discover_source_files(
            self.settings.project_root,
            self.settings.source_extensions,
            self.settings.ignored_dirs,
        )
        related_paths = self._related_files(changed_file, files)
        related = []
        budget = self.settings.related_context_bytes
        for path in related_paths[: self.settings.related_file_limit]:
            text = read_text_limited(path, min(self.settings.max_file_bytes, budget))
            budget -= len(text.encode("utf-8", errors="ignore"))
            related.append(
                {
                    "path": relative_to_root(path, self.settings.project_root),
                    "content": text,
                }
            )
            if budget <= 0:
                break

        return {
            "project_root": str(self.settings.project_root),
            "frameworks": self._detect_frameworks(files),
            "changed_file": relative_to_root(changed_file, self.settings.project_root),
            "related_files": related,
        }

    def context_for_traceback(self, traceback_text: str) -> dict[str, Any]:
        related = []
        for file_name, _line in TRACEBACK_FILE_RE.findall(traceback_text):
            path = Path(file_name)
            if not path.is_absolute():
                path = self.settings.project_root / path
            if path.exists() and path.is_file():
                related.append(
                    {
                        "path": relative_to_root(path, self.settings.project_root),
                        "content": read_text_limited(path, self.settings.max_file_bytes),
                    }
                )
        return {
            "project_root": str(self.settings.project_root),
            "related_files": related[: self.settings.related_file_limit],
        }

    def _related_files(self, changed_file: Path, files: list[Path]) -> list[Path]:
        if not changed_file.exists():
            return []
        text = read_text_limited(changed_file, min(self.settings.max_file_bytes, 30_000))
        related: list[Path] = []
        if changed_file.suffix == ".py":
            related.extend(self._python_import_matches(text, files))
        if changed_file.suffix in {".js", ".jsx", ".ts", ".tsx"}:
            related.extend(self._js_import_matches(changed_file, text))

        sibling_candidates = [
            path
            for path in changed_file.parent.iterdir()
            if path.is_file()
            and path != changed_file
            and path.suffix in self.settings.source_extensions
        ]
        related.extend(sibling_candidates)

        unique: list[Path] = []
        seen: set[Path] = set()
        for path in related:
            resolved = path.resolve()
            if resolved not in seen and path.exists():
                seen.add(resolved)
                unique.append(path)
        return unique

    def _python_import_matches(self, text: str, files: list[Path]) -> list[Path]:
        module_names = {match[0] or match[1] for match in PY_IMPORT_RE.findall(text)}
        candidates: list[Path] = []
        for module in module_names:
            module_path = Path(*module.split("."))
            for path in files:
                relative = path.relative_to(self.settings.project_root)
                if relative.with_suffix("") == module_path or relative.name == f"{module_path.name}.py":
                    candidates.append(path)
        return candidates

    def _js_import_matches(self, changed_file: Path, text: str) -> list[Path]:
        candidates: list[Path] = []
        for match in JS_IMPORT_RE.finditer(text):
            raw = match.group("path") or match.group("dynamic")
            if not raw:
                continue
            base = (changed_file.parent / raw).resolve()
            for suffix in ["", ".ts", ".tsx", ".js", ".jsx", "/index.tsx", "/index.ts", "/index.jsx", "/index.js"]:
                candidate = Path(f"{base}{suffix}")
                if candidate.exists() and candidate.is_file():
                    candidates.append(candidate)
                    break
        return candidates

    def _detect_frameworks(self, files: list[Path]) -> list[str]:
        names = {path.name for path in files}
        frameworks: list[str] = []
        if "manage.py" in names or any(path.name == "settings.py" for path in files):
            frameworks.append("django")
        if (self.settings.project_root / "package.json").exists() or any(
            path.suffix in {".jsx", ".tsx"} for path in files
        ):
            frameworks.append("react")
        return frameworks

