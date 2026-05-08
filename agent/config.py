from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path

from core.cache import AnalysisCacheSettings
from core.file_utils import DEFAULT_IGNORED_DIRS, DEFAULT_SOURCE_EXTENSIONS
from core.issues import (
    DEFAULT_FLAKE8_FORMATTING_CODES,
    DEFAULT_MYPY_SUPPRESSED_IMPORT_MODULES,
    IssueFilterSettings,
)


def _bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _csv_env(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    value = os.getenv(name)
    if value is None:
        return default
    return tuple(item.strip() for item in value.split(",") if item.strip())


@dataclass(frozen=True, slots=True)
class Settings:
    project_root: Path
    debounce_seconds: float
    max_file_bytes: int
    static_timeout_seconds: int
    ai_timeout_seconds: float
    max_concurrent_file_analyses: int
    related_file_limit: int
    related_context_bytes: int
    openai_api_key: str | None
    openai_model: str
    enable_ai: bool
    semgrep_config: str
    enabled_static_analyzers: tuple[str, ...]
    source_extensions: tuple[str, ...]
    ignored_dirs: tuple[str, ...]
    cache: AnalysisCacheSettings
    issue_filter: IssueFilterSettings
    logs_dir: Path

    @classmethod
    def from_env(cls, project_root: Path | None = None) -> "Settings":
        root = (project_root or Path.cwd()).resolve()
        analyzers = os.getenv(
            "DEVGUARD_ANALYZERS",
            "pylint,flake8,mypy,bandit,semgrep",
        )
        extensions = os.getenv("DEVGUARD_SOURCE_EXTENSIONS")
        ignored_dirs = os.getenv("DEVGUARD_IGNORED_DIRS")
        default_ignored_dirs = tuple(sorted(set(DEFAULT_IGNORED_DIRS) | {"migrations"}))
        cache_path = os.getenv("DEVGUARD_CACHE_PATH")
        return cls(
            project_root=root,
            debounce_seconds=_float_env("DEVGUARD_DEBOUNCE_SECONDS", 0.75),
            max_file_bytes=_int_env("DEVGUARD_MAX_FILE_BYTES", 80_000),
            static_timeout_seconds=_int_env("DEVGUARD_STATIC_TIMEOUT_SECONDS", 45),
            ai_timeout_seconds=_float_env("DEVGUARD_AI_TIMEOUT_SECONDS", 60.0),
            max_concurrent_file_analyses=_int_env("DEVGUARD_MAX_CONCURRENT_FILE_ANALYSES", 4),
            related_file_limit=_int_env("DEVGUARD_RELATED_FILE_LIMIT", 6),
            related_context_bytes=_int_env("DEVGUARD_RELATED_CONTEXT_BYTES", 12_000),
            openai_api_key=os.getenv("DEVGUARD_OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY"),
            openai_model=os.getenv("DEVGUARD_OPENAI_MODEL", "gpt-4.1-mini"),
            enable_ai=_bool_env("DEVGUARD_ENABLE_AI", True),
            semgrep_config=os.getenv("DEVGUARD_SEMGREP_CONFIG", "auto"),
            enabled_static_analyzers=tuple(
                item.strip() for item in analyzers.split(",") if item.strip()
            ),
            source_extensions=tuple(
                item.strip()
                for item in (extensions.split(",") if extensions else DEFAULT_SOURCE_EXTENSIONS)
                if item.strip()
            ),
            ignored_dirs=tuple(
                item.strip()
                for item in (ignored_dirs.split(",") if ignored_dirs else default_ignored_dirs)
                if item.strip()
            ),
            cache=AnalysisCacheSettings(
                enabled=_bool_env("DEVGUARD_CACHE_ENABLED", True),
                path=Path(cache_path).resolve() if cache_path else root / ".devguard" / "cache.json",
            ),
            issue_filter=IssueFilterSettings(
                show_low_severity=_bool_env("DEVGUARD_SHOW_LOW_SEVERITY", False),
                ignore_migrations=_bool_env("DEVGUARD_IGNORE_MIGRATIONS", True),
                ignore_formatting_flake8=_bool_env("DEVGUARD_IGNORE_FORMATTING_FLAKE8", True),
                suppress_django_drf_mypy_imports=_bool_env(
                    "DEVGUARD_SUPPRESS_DJANGO_DRF_MYPY_IMPORTS",
                    True,
                ),
                actionable_only=_bool_env("DEVGUARD_ACTIONABLE_ONLY", True),
                preserve_high_critical=_bool_env("DEVGUARD_PRESERVE_HIGH_CRITICAL", True),
                show_filter_summary=_bool_env("DEVGUARD_SHOW_FILTER_SUMMARY", False),
                ignored_path_parts=_csv_env("DEVGUARD_IGNORED_ISSUE_PATH_PARTS", ()),
                flake8_formatting_codes=_csv_env(
                    "DEVGUARD_FLAKE8_FORMATTING_CODES",
                    DEFAULT_FLAKE8_FORMATTING_CODES,
                ),
                mypy_suppressed_import_modules=_csv_env(
                    "DEVGUARD_MYPY_SUPPRESSED_IMPORT_MODULES",
                    DEFAULT_MYPY_SUPPRESSED_IMPORT_MODULES,
                ),
            ),
            logs_dir=root / "logs",
        )

    def with_ai(self, enabled: bool) -> "Settings":
        return replace(self, enable_ai=enabled)
