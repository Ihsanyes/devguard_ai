from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent.config import Settings
from core.file_utils import relative_to_root
from core.issues import Issue


class PromptBuilder:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def for_code_review(
        self,
        path: Path,
        code: str,
        context: dict[str, Any],
        static_issues: list[Issue],
    ) -> tuple[str, str]:
        system = (
            "You are DevGuard AI, a senior local coding assistant for Django and React projects. "
            "Prioritize correctness, security, crash prevention, and low-noise actionable fixes. "
            "Return strict JSON only."
        )
        static_payload = [
            {
                "severity": issue.severity.value,
                "issue_type": issue.issue_type,
                "message": issue.message,
                "file_path": issue.file_path,
                "line": issue.line,
                "source": issue.source,
            }
            for issue in static_issues[:20]
        ]
        user = {
            "task": "Analyze the changed file and related context. Identify only real, actionable issues.",
            "response_schema": self._schema(),
            "changed_file": relative_to_root(path, self.settings.project_root),
            "changed_code": code,
            "static_issues": static_payload,
            "project_context": context,
            "rules": [
                "Use severity LOW, MEDIUM, HIGH, or CRITICAL.",
                "Prefer Django ORM and DRF permission/auth best practices.",
                "For React, check hooks, state updates, API usage, and memory leaks.",
                "Do not duplicate static analyzer findings unless you add root-cause value.",
                "If the code is safe, return an empty issues array.",
            ],
        }
        return system, json.dumps(user, indent=2)

    def for_traceback(self, traceback_text: str, context: dict[str, Any]) -> tuple[str, str]:
        system = (
            "You are DevGuard AI. Explain traceback root causes and recommend precise code fixes. "
            "Return strict JSON only."
        )
        user = {
            "task": "Analyze this traceback and related project files.",
            "response_schema": self._schema(),
            "traceback": traceback_text,
            "project_context": context,
        }
        return system, json.dumps(user, indent=2)

    def _schema(self) -> dict[str, Any]:
        return {
            "issues": [
                {
                    "severity": "LOW|MEDIUM|HIGH|CRITICAL",
                    "issue_type": "short category",
                    "file_path": "relative or absolute path",
                    "line": "line number or null",
                    "message": "short finding title",
                    "reason": "why this is a problem",
                    "recommended_fix": "specific fix",
                    "improved_code": "optional corrected code",
                }
            ]
        }

