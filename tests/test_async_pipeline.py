from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import replace
from pathlib import Path
from threading import Barrier, Event

from agent.config import Settings
from agent.runtime import DevGuardAgent
from analyzers.base import AnalyzerOutcome
from analyzers.static_pipeline import StaticAnalyzerPipeline
from core.cache import AnalysisCacheSettings
from core.issues import Issue, IssueFilterSettings, Severity
from watcher.async_runner import AsyncAnalysisRunner


def test_static_pipeline_runs_analyzers_concurrently() -> None:
    barrier = Barrier(2)
    settings = replace(
        Settings.from_env(Path(".")),
        enabled_static_analyzers=(),
        static_timeout_seconds=2,
        issue_filter=IssueFilterSettings(show_low_severity=True),
    )
    pipeline = StaticAnalyzerPipeline(settings)
    pipeline.analyzers = [
        BarrierAnalyzer("one", barrier),
        BarrierAnalyzer("two", barrier),
    ]  # type: ignore[list-item]

    issues = asyncio.run(pipeline.analyze_async(Path("app/views.py")))

    assert {issue.source for issue in issues} == {"one", "two"}


def test_static_pipeline_timeout_is_reported_cleanly() -> None:
    settings = replace(
        Settings.from_env(Path(".")),
        enabled_static_analyzers=(),
        static_timeout_seconds=0.05,
    )
    pipeline = StaticAnalyzerPipeline(settings)
    pipeline.analyzers = [SlowAnalyzer()]  # type: ignore[list-item]

    assert asyncio.run(pipeline.analyze_async(Path("app/views.py"))) == []
    assert "timed out" in pipeline.last_messages["slow"]


def test_static_pipeline_exception_is_reported_cleanly() -> None:
    settings = replace(Settings.from_env(Path(".")), enabled_static_analyzers=())
    pipeline = StaticAnalyzerPipeline(settings)
    pipeline.analyzers = [ExplodingAnalyzer()]  # type: ignore[list-item]

    assert asyncio.run(pipeline.analyze_async(Path("app/views.py"))) == []
    assert "unexpected error" in pipeline.last_messages["explode"]


def test_async_analysis_runner_submit_is_non_blocking() -> None:
    completed = Event()

    async def callback(path: Path, event_type: str) -> None:
        await asyncio.sleep(0.1)
        completed.set()

    runner = AsyncAnalysisRunner(callback, max_concurrency=1)
    runner.start()
    try:
        started = time.perf_counter()
        future = runner.submit(Path("app/views.py"), "modified")
        elapsed = time.perf_counter() - started

        assert future is not None
        assert elapsed < 0.05
        assert completed.wait(timeout=1)
    finally:
        runner.stop()


def test_runtime_ai_timeout_isolated_from_static_analysis() -> None:
    root = Path("tests/cache_workspace").resolve()
    path = root / f"async_timeout_views_{uuid.uuid4().hex}.py"
    path.write_text("print('x')", encoding="utf-8")
    settings = replace(
        Settings.from_env(root),
        enabled_static_analyzers=(),
        enable_ai=True,
        ai_timeout_seconds=0.05,
        cache=AnalysisCacheSettings(path=root / f"async_timeout_cache_{uuid.uuid4().hex}.json"),
    )
    agent = DevGuardAgent(settings)
    agent.ai_analyzer = SlowAIAnalyzer()  # type: ignore[assignment]

    file_hash = agent.cache.file_hash(path)
    issues = asyncio.run(
        agent._run_ai_analysis(path, file_hash, _static_code_reader("print('x')"), [])
    )

    assert issues == []


def _static_code_reader(code: str):
    async def read_code() -> str:
        return code

    return read_code


class BarrierAnalyzer:
    def __init__(self, tool_name: str, barrier: Barrier) -> None:
        self.tool_name = tool_name
        self.barrier = barrier

    def analyze(self, path: Path) -> AnalyzerOutcome:
        self.barrier.wait(timeout=1)
        return AnalyzerOutcome(
            self.tool_name,
            issues=[
                Issue(
                    severity=Severity.MEDIUM,
                    issue_type="concurrency",
                    message=self.tool_name,
                    file_path=str(path),
                    source=self.tool_name,
                    recommendation="Keep this concurrent.",
                )
            ],
        )


class SlowAnalyzer:
    tool_name = "slow"

    def analyze(self, path: Path) -> AnalyzerOutcome:
        time.sleep(0.2)
        return AnalyzerOutcome(self.tool_name)


class ExplodingAnalyzer:
    tool_name = "explode"

    def analyze(self, path: Path) -> AnalyzerOutcome:
        raise RuntimeError("boom")


class SlowAIAnalyzer:
    def analyze(self, path: Path, code: str, issues: list[Issue]) -> list[Issue]:
        time.sleep(0.2)
        return []
