from __future__ import annotations

from pathlib import Path
from shutil import which

from agent.config import Settings
from analyzers.bandit_analyzer import BanditAnalyzer
from analyzers.base import BaseAnalyzer
from analyzers.flake8_analyzer import Flake8Analyzer
from analyzers.mypy_analyzer import MypyAnalyzer
from analyzers.pylint_analyzer import PylintAnalyzer
from analyzers.semgrep_analyzer import SemgrepAnalyzer
from core.issues import Issue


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
        self.last_messages: dict[str, str] = {}

    def analyze(self, path: Path) -> list[Issue]:
        issues: list[Issue] = []
        for analyzer in self.analyzers:
            outcome = analyzer.analyze(path)
            if outcome.message:
                self.last_messages[outcome.tool] = outcome.message
            if outcome.skipped:
                continue
            issues.extend(outcome.issues)
        return issues

    def tool_status(self) -> dict[str, str]:
        status: dict[str, str] = {}
        for analyzer in self.analyzers:
            status[analyzer.tool_name] = "available" if which(analyzer.tool_name) else "missing"
        return status

