from __future__ import annotations

import asyncio
import os
import uuid
from dataclasses import replace
from pathlib import Path

from agent.config import Settings
from agent.runtime import DevGuardAgent
from analyzers.base import AnalyzerOutcome
from analyzers.static_pipeline import StaticAnalyzerPipeline
from core.cache import AnalysisCache, AnalysisCacheSettings
from core.issues import Issue, IssueFilterSettings, Severity


def test_cache_persists_stage_results_by_file_hash() -> None:
    root = cache_workspace()
    path = unique_workspace_path("persist_views", ".py")
    path.write_text("print('hello')", encoding="utf-8")
    settings = AnalysisCacheSettings(path=unique_workspace_path("persist_cache", ".json"))
    cache = AnalysisCache(root, settings)
    file_hash = cache.file_hash(path)
    issue = make_issue(path)

    assert cache.note_file(path, file_hash) is False
    cache.store_stage(path, file_hash, "static:pylint", "sig", [issue])

    reloaded = AnalysisCache(root, settings)
    cached = reloaded.get_stage(path, file_hash, "static:pylint", "sig")

    assert cached is not None
    assert cached[0].message == issue.message
    assert reloaded.stats.stage_hits == 1


def test_cache_invalidates_only_when_file_hash_changes() -> None:
    root = cache_workspace()
    path = unique_workspace_path("invalidate_views", ".py")
    path.write_text("print('one')", encoding="utf-8")
    cache = AnalysisCache(root, AnalysisCacheSettings(path=unique_workspace_path("invalidate_cache", ".json")))
    first_hash = cache.file_hash(path)
    cache.note_file(path, first_hash)
    cache.store_stage(path, first_hash, "framework", "sig", [make_issue(path)])

    assert cache.note_file(path, first_hash) is True

    path.write_text("print('two')", encoding="utf-8")
    second_hash = cache.file_hash(path)

    assert cache.note_file(path, second_hash) is False
    assert cache.get_stage(path, second_hash, "framework", "sig") is None
    assert cache.stats.invalidations == 1


def test_static_pipeline_reuses_cached_analyzer_results() -> None:
    root = cache_workspace()
    path = unique_workspace_path("static_views", ".py")
    path.write_text("print('hello')", encoding="utf-8")
    settings = replace(
        Settings.from_env(root),
        enabled_static_analyzers=(),
        issue_filter=IssueFilterSettings(show_low_severity=True),
        cache=AnalysisCacheSettings(path=unique_workspace_path("static_cache", ".json")),
    )
    cache = AnalysisCache(root, settings.cache)
    analyzer = CountingAnalyzer()
    pipeline = StaticAnalyzerPipeline(settings, cache)
    pipeline.analyzers = [analyzer]  # type: ignore[list-item]
    file_hash = cache.file_hash(path)

    first = asyncio.run(pipeline.analyze_async(path, file_hash=file_hash))
    second = asyncio.run(pipeline.analyze_async(path, file_hash=file_hash))

    assert len(first) == 1
    assert len(second) == 1
    assert analyzer.calls == 1
    assert cache.stats.stage_hits == 1


def test_runtime_reuses_cached_framework_results_for_unchanged_file() -> None:
    root = cache_workspace()
    path = unique_workspace_path("runtime_views", ".py")
    path.write_text("print('hello')", encoding="utf-8")
    settings = replace(
        Settings.from_env(root),
        enabled_static_analyzers=(),
        enable_ai=False,
        issue_filter=IssueFilterSettings(show_low_severity=True),
        cache=AnalysisCacheSettings(path=unique_workspace_path("runtime_cache", ".json")),
    )
    checker = CountingChecker()
    agent = DevGuardAgent(settings)
    agent.framework_checkers = [checker]

    first = asyncio.run(agent.analyze_file_async(path, event_type="scan"))
    second = asyncio.run(agent.analyze_file_async(path, event_type="scan"))

    assert len(first) == 1
    assert len(second) == 1
    assert checker.calls == 1
    assert agent.cache.stats.unchanged_files == 1
    assert agent.cache.stats.stage_hits >= 1


def test_config_reads_cache_settings_from_environment() -> None:
    root = cache_workspace()
    cache_path = root / "env_cache.json"
    previous = {
        "DEVGUARD_CACHE_ENABLED": os.environ.get("DEVGUARD_CACHE_ENABLED"),
        "DEVGUARD_CACHE_PATH": os.environ.get("DEVGUARD_CACHE_PATH"),
    }
    os.environ["DEVGUARD_CACHE_ENABLED"] = "false"
    os.environ["DEVGUARD_CACHE_PATH"] = str(cache_path)

    try:
        settings = Settings.from_env(root)
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    assert settings.cache.enabled is False
    assert settings.cache.path == cache_path.resolve()


def cache_workspace() -> Path:
    return Path("tests/cache_workspace").resolve()


def unique_workspace_path(prefix: str, suffix: str) -> Path:
    return cache_workspace() / f"{prefix}_{uuid.uuid4().hex}{suffix}"


def make_issue(path: Path, source: str = "test") -> Issue:
    return Issue(
        severity=Severity.MEDIUM,
        issue_type="cached",
        message="Cached issue",
        file_path=str(path),
        source=source,
        recommendation="Use cached result.",
    )


class CountingAnalyzer:
    tool_name = "counting"

    def __init__(self) -> None:
        self.calls = 0

    def analyze(self, path: Path) -> AnalyzerOutcome:
        self.calls += 1
        return AnalyzerOutcome(self.tool_name, issues=[make_issue(path, self.tool_name)])


class CountingChecker:
    def __init__(self) -> None:
        self.calls = 0

    def analyze(self, path: Path, code: str, project_root: Path) -> list[Issue]:
        self.calls += 1
        return [make_issue(path, "framework")]
