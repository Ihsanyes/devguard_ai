from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from shutil import which

from agent.config import Settings
from analyzers.bandit_analyzer import BanditAnalyzer
from analyzers.base import AnalyzerOutcome, BaseAnalyzer
from analyzers.flake8_analyzer import Flake8Analyzer
from analyzers.mypy_analyzer import MypyAnalyzer
from analyzers.pylint_analyzer import PylintAnalyzer
from analyzers.semgrep_analyzer import SemgrepAnalyzer
from core.issues import Issue, IssueFilter


class StaticAnalyzerPipeline:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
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

    def analyze(self, path: Path) -> list[Issue]:
        issues: list[Issue] = []

        with ThreadPoolExecutor(max_workers=len(self.analyzers) or 1) as executor:
            future_to_analyzer = {
                executor.submit(analyzer.analyze, path): analyzer
                for analyzer in self.analyzers
            }

            for future in as_completed(future_to_analyzer):
                try:
                    outcome: AnalyzerOutcome = future.result()
                except Exception as exc:
                    analyzer = future_to_analyzer[future]
                    self.last_messages[analyzer.tool_name] = f"unexpected error: {exc}"
                    continue

                if outcome.message:
                    self.last_messages[outcome.tool] = outcome.message
                if outcome.skipped:
                    continue
                issues.extend(outcome.issues)

        return self.issue_filter.filter(issues)

    def tool_status(self) -> dict[str, str]:
        status: dict[str, str] = {}
        for analyzer in self.analyzers:
            status[analyzer.tool_name] = "available" if which(analyzer.tool_name) else "missing"
        return status