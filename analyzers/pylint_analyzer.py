from __future__ import annotations

import json
from pathlib import Path

from agent.config import Settings
from analyzers.base import AnalyzerOutcome, BaseAnalyzer
from analyzers.tooling import run_tool
from core.issues import Issue, Severity


class PylintAnalyzer(BaseAnalyzer):
    tool_name = "pylint"
    supported_extensions = (".py",)

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def analyze(self, path: Path) -> AnalyzerOutcome:
        if not self.supports(path):
            return AnalyzerOutcome(self.tool_name, skipped=True, message="unsupported file type")

        result = run_tool(
            ["pylint", "--output-format=json", "--score=n", str(path)],
            self.settings.project_root,
            self.settings.static_timeout_seconds,
        )
        if not result.available:
            return AnalyzerOutcome(self.tool_name, skipped=True, message=result.message)

        try:
            payload = json.loads(result.stdout or "[]")
        except json.JSONDecodeError:
            payload = []

        issues = [
            Issue(
                severity=_severity_from_pylint(item.get("type")),
                issue_type=item.get("symbol") or item.get("message-id") or "pylint",
                message=item.get("message") or "",
                file_path=item.get("path") or str(path),
                line=item.get("line"),
                column=item.get("column"),
                reason=item.get("message") or "",
                recommendation="Review the pylint finding and adjust the implementation or local lint rule.",
                source=self.tool_name,
                metadata={"message_id": item.get("message-id")},
            )
            for item in payload
        ]
        return AnalyzerOutcome(self.tool_name, issues=issues)


def _severity_from_pylint(kind: str | None) -> Severity:
    if kind in {"fatal", "error"}:
        return Severity.HIGH
    if kind == "warning":
        return Severity.MEDIUM
    return Severity.LOW

