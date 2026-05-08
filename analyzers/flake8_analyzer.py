from __future__ import annotations

import re
from pathlib import Path

from agent.config import Settings
from analyzers.base import AnalyzerOutcome, BaseAnalyzer
from analyzers.tooling import run_tool
from core.issues import Issue, Severity

FLAKE8_RE = re.compile(r"^(?P<file>.*?):(?P<line>\d+):(?P<col>\d+): (?P<code>\S+) (?P<msg>.*)$")


class Flake8Analyzer(BaseAnalyzer):
    tool_name = "flake8"
    supported_extensions = (".py",)

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def analyze(self, path: Path) -> AnalyzerOutcome:
        if not self.supports(path):
            return AnalyzerOutcome(self.tool_name, skipped=True, message="unsupported file type")

        result = run_tool(
            ["flake8", str(path)],
            self.settings.project_root,
            self.settings.static_timeout_seconds,
        )
        if not result.available:
            return AnalyzerOutcome(self.tool_name, skipped=True, message=result.message)

        issues: list[Issue] = []
        for line in result.stdout.splitlines():
            match = FLAKE8_RE.match(line)
            if not match:
                continue
            code = match.group("code")
            issues.append(
                Issue(
                    severity=Severity.HIGH if code.startswith("F") else Severity.LOW,
                    issue_type=code,
                    message=match.group("msg"),
                    file_path=match.group("file"),
                    line=int(match.group("line")),
                    column=int(match.group("col")),
                    reason=match.group("msg"),
                    recommendation="Fix the style or correctness issue reported by flake8.",
                    source=self.tool_name,
                )
            )
        return AnalyzerOutcome(self.tool_name, issues=issues)

