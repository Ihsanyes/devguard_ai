from __future__ import annotations

import asyncio
import json
from pathlib import Path
from shutil import which
from threading import Lock

from agent.config import Settings
from analyzers.bandit_analyzer import BanditAnalyzer
from analyzers.base import AnalyzerOutcome, BaseAnalyzer
from analyzers.flake8_analyzer import Flake8Analyzer
from analyzers.mypy_analyzer import MypyAnalyzer
from analyzers.pylint_analyzer import PylintAnalyzer
from analyzers.semgrep_analyzer import SemgrepAnalyzer
from core.cache import CACHE_ENGINE_VERSION, AnalysisCache
from core.issues import Issue, IssueFilter


class StaticAnalyzerPipeline:
    def __init__(self, settings: Settings, cache: AnalysisCache | None = None) -> None:
        self.settings = settings
        self.cache = cache
        available: dict[str, BaseAnalyzer] = {
            "pylint": PylintAnalyzer(settings),
            "flake8": Flake8Analyzer(settings),
            "mypy": MypyAnalyzer(settings),
            "bandit": BanditAnalyzer(settings),
            "semgrep": SemgrepAnalyzer(settings),
        }
        self.analyzers = [
            available[name]
            for name in settings.enabled_static_analyzers
            if name in available
        ]
        self.issue_filter = IssueFilter(settings.issue_filter)
        self.last_messages: dict[str, str] = {}
        self._messages_lock = Lock()

    def analyze(self, path: Path, file_hash: str | None = None) -> list[Issue]:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.analyze_async(path, file_hash=file_hash))
        raise RuntimeError("StaticAnalyzerPipeline.analyze() cannot run inside an active event loop")

    async def analyze_async(self, path: Path, file_hash: str | None = None) -> list[Issue]:
        issues: list[Issue] = []
        if file_hash is None and self.cache and self.cache.enabled and path.exists():
            file_hash = await asyncio.to_thread(self.cache.file_hash, path)

        tasks = [
            self._run_analyzer(analyzer, path, file_hash=file_hash)
            for analyzer in self.analyzers
        ]
        if not tasks:
            return issues

        outcomes = await asyncio.gather(*tasks)
        for outcome in outcomes:
            if outcome.message:
                self._record_message(outcome.tool, outcome.message)
            if outcome.skipped:
                continue
            issues.extend(outcome.issues)

        return self.issue_filter.filter(issues)

    async def _run_analyzer(
        self,
        analyzer: BaseAnalyzer,
        path: Path,
        file_hash: str | None = None,
    ) -> AnalyzerOutcome:
        stage = f"static:{analyzer.tool_name}"
        signature = self._analyzer_signature(analyzer)
        if self.cache and file_hash:
            cached = self.cache.get_stage(path, file_hash, stage, signature)
            if cached is not None:
                return AnalyzerOutcome(analyzer.tool_name, issues=cached)

        try:
            outcome = await asyncio.wait_for(
                asyncio.to_thread(analyzer.analyze, path),
                timeout=self.settings.static_timeout_seconds,
            )
            if self.cache and file_hash and not outcome.skipped:
                self.cache.store_stage(path, file_hash, stage, signature, outcome.issues)
            return outcome
        except TimeoutError:
            return AnalyzerOutcome(
                analyzer.tool_name,
                skipped=True,
                message=f"timed out after {self.settings.static_timeout_seconds}s",
            )
        except Exception as exc:
            return AnalyzerOutcome(
                analyzer.tool_name,
                skipped=True,
                message=f"unexpected error: {exc}",
            )

    def _analyzer_signature(self, analyzer: BaseAnalyzer) -> str:
        payload = {
            "cache_engine": CACHE_ENGINE_VERSION,
            "stage": "static",
            "tool": analyzer.tool_name,
            "semgrep_config": self.settings.semgrep_config,
            "timeout": self.settings.static_timeout_seconds,
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":"))

    def cache_signature(self) -> str:
        payload = {
            "cache_engine": CACHE_ENGINE_VERSION,
            "stage": "static-pipeline",
            "tools": [analyzer.tool_name for analyzer in self.analyzers],
            "tool_status": self.tool_status(),
            "analyzers": [
                self._analyzer_signature(analyzer)
                for analyzer in self.analyzers
            ],
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":"))

    def _record_message(self, tool: str, message: str) -> None:
        with self._messages_lock:
            self.last_messages[tool] = message

    def tool_status(self) -> dict[str, str]:
        status: dict[str, str] = {}
        for analyzer in self.analyzers:
            status[analyzer.tool_name] = "available" if which(analyzer.tool_name) else "missing"
        return status
