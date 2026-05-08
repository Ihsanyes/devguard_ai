from __future__ import annotations

import asyncio
import sys
import time
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.config import Settings
from analyzers.base import AnalyzerOutcome
from analyzers.static_pipeline import StaticAnalyzerPipeline
from core.issues import Issue, IssueFilterSettings, Severity


class SleepAnalyzer:
    def __init__(self, tool_name: str, delay: float) -> None:
        self.tool_name = tool_name
        self.delay = delay

    def analyze(self, path: Path) -> AnalyzerOutcome:
        time.sleep(self.delay)
        return AnalyzerOutcome(
            self.tool_name,
            issues=[
                Issue(
                    severity=Severity.MEDIUM,
                    issue_type="benchmark",
                    message=f"{self.tool_name} finished",
                    file_path=str(path),
                    source=self.tool_name,
                    recommendation="Benchmark fixture.",
                )
            ],
        )


async def run_async_pipeline(analyzers: list[SleepAnalyzer]) -> float:
    settings = replace(
        Settings.from_env(Path(".")),
        enabled_static_analyzers=(),
        static_timeout_seconds=5,
        issue_filter=IssueFilterSettings(show_low_severity=True),
    )
    pipeline = StaticAnalyzerPipeline(settings)
    pipeline.analyzers = analyzers  # type: ignore[list-item]
    started = time.perf_counter()
    await pipeline.analyze_async(Path("benchmark.py"))
    return time.perf_counter() - started


def run_sequential(analyzers: list[SleepAnalyzer]) -> float:
    started = time.perf_counter()
    for analyzer in analyzers:
        analyzer.analyze(Path("benchmark.py"))
    return time.perf_counter() - started


def main() -> None:
    analyzers = [SleepAnalyzer(f"tool-{index}", 0.25) for index in range(5)]
    sequential = run_sequential(analyzers)
    concurrent = asyncio.run(run_async_pipeline(analyzers))
    speedup = sequential / concurrent if concurrent else 0
    print(f"Sequential: {sequential:.3f}s")
    print(f"Async concurrent: {concurrent:.3f}s")
    print(f"Speedup: {speedup:.2f}x")


if __name__ == "__main__":
    main()
