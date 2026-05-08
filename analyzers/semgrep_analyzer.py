from __future__ import annotations

import json
from pathlib import Path

from agent.config import Settings
from analyzers.base import AnalyzerOutcome, BaseAnalyzer
from analyzers.tooling import run_tool
from core.issues import Issue, Severity


class SemgrepAnalyzer(BaseAnalyzer):
    tool_name = "semgrep"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def analyze(self, path: Path) -> AnalyzerOutcome:
        args = [
            "semgrep",
            "--json",
            "--quiet",
            "--config",
            self.settings.semgrep_config,
            str(path),
        ]
        result = run_tool(args, self.settings.project_root, self.settings.static_timeout_seconds)
        if not result.available:
            return AnalyzerOutcome(self.tool_name, skipped=True, message=result.message)

        try:
            payload = json.loads(result.stdout or "{}")
        except json.JSONDecodeError:
            payload = {}

        issues: list[Issue] = []
        for item in payload.get("results", []):
            extra = item.get("extra", {})
            start = item.get("start", {})
            issues.append(
                Issue(
                    severity=_severity_from_semgrep(extra.get("severity")),
                    issue_type=item.get("check_id") or "semgrep",
                    message=extra.get("message") or "",
                    file_path=item.get("path") or str(path),
                    line=start.get("line"),
                    column=start.get("col"),
                    reason=extra.get("message") or "",
                    recommendation=extra.get("fix") or "Review and apply the Semgrep recommendation.",
                    code_suggestion=extra.get("fix"),
                    source=self.tool_name,
                    metadata={"metadata": extra.get("metadata", {})},
                )
            )
        return AnalyzerOutcome(self.tool_name, issues=issues)


def _severity_from_semgrep(value: str | None) -> Severity:
    normalized = (value or "INFO").upper()
    if normalized == "ERROR":
        return Severity.HIGH
    if normalized == "WARNING":
        return Severity.MEDIUM
    return Severity.LOW

