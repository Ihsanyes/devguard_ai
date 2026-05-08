from __future__ import annotations

import re
from pathlib import Path

from agent.config import Settings
from analyzers.base import AnalyzerOutcome, BaseAnalyzer
from analyzers.tooling import run_tool
from core.issues import Issue, Severity

MYPY_RE = re.compile(
    r"^(?P<file>.*?):(?P<line>\d+):(?:(?P<col>\d+):)? (?P<level>error|note): (?P<msg>.*)$"
)


class MypyAnalyzer(BaseAnalyzer):
    tool_name = "mypy"
    supported_extensions = (".py",)

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def analyze(self, path: Path) -> AnalyzerOutcome:
        if not self.supports(path):
            return AnalyzerOutcome(self.tool_name, skipped=True, message="unsupported file type")

        result = run_tool(
            ["mypy", "--show-column-numbers", "--no-error-summary", str(path)],
            self.settings.project_root,
            self.settings.static_timeout_seconds,
        )
        if not result.available:
            return AnalyzerOutcome(self.tool_name, skipped=True, message=result.message)

        issues: list[Issue] = []
        for line in result.stdout.splitlines():
            match = MYPY_RE.match(line)
            if not match or match.group("level") == "note":
                continue
            issues.append(
                Issue(
                    severity=Severity.MEDIUM,
                    issue_type="type-error",
                    message=match.group("msg"),
                    file_path=match.group("file"),
                    line=int(match.group("line")),
                    column=int(match.group("col")) if match.group("col") else None,
                    reason=match.group("msg"),
                    recommendation="Add or correct type annotations and align the value with its expected type.",
                    source=self.tool_name,
                )
            )
        return AnalyzerOutcome(self.tool_name, issues=issues)

