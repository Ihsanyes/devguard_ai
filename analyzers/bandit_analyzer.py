from __future__ import annotations

import json
from pathlib import Path

from agent.config import Settings
from analyzers.base import AnalyzerOutcome, BaseAnalyzer
from analyzers.tooling import run_tool
from core.issues import Issue, normalize_severity


class BanditAnalyzer(BaseAnalyzer):
    tool_name = "bandit"
    supported_extensions = (".py",)

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def analyze(self, path: Path) -> AnalyzerOutcome:
        if not self.supports(path):
            return AnalyzerOutcome(self.tool_name, skipped=True, message="unsupported file type")

        result = run_tool(
            ["bandit", "-q", "-f", "json", str(path)],
            self.settings.project_root,
            self.settings.static_timeout_seconds,
        )
        if not result.available:
            return AnalyzerOutcome(self.tool_name, skipped=True, message=result.message)

        try:
            payload = json.loads(result.stdout or "{}")
        except json.JSONDecodeError:
            payload = {}

        issues = [
            Issue(
                severity=normalize_severity(item.get("issue_severity")),
                issue_type=item.get("test_id") or "bandit",
                message=item.get("issue_text") or "",
                file_path=item.get("filename") or str(path),
                line=item.get("line_number"),
                reason=item.get("issue_text") or "",
                recommendation="Use a safer implementation for the security-sensitive code Bandit flagged.",
                source=self.tool_name,
                metadata={
                    "confidence": item.get("issue_confidence"),
                    "test_name": item.get("test_name"),
                },
            )
            for item in payload.get("results", [])
        ]
        return AnalyzerOutcome(self.tool_name, issues=issues)

