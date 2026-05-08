from __future__ import annotations

import json
import re

from core.issues import Issue, Severity


class ResponseParser:
    def parse_issues(
        self,
        response_text: str,
        default_file: str | None = None,
        default_source: str = "ai",
    ) -> list[Issue]:
        payload = self._load_json(response_text)
        if payload is None:
            return [
                Issue(
                    severity=Severity.LOW,
                    issue_type="AI analysis",
                    message="AI returned non-JSON analysis",
                    file_path=default_file,
                    reason=response_text.strip()[:1000],
                    recommendation="Ask the model to retry with JSON output.",
                    source=default_source,
                )
            ]

        if isinstance(payload, list):
            raw_issues = payload
        elif isinstance(payload, dict):
            raw_issues = payload.get("issues", [])
        else:
            raw_issues = []
        if not isinstance(raw_issues, list):
            return []

        issues: list[Issue] = []
        for item in raw_issues:
            if not isinstance(item, dict):
                continue
            issue = Issue.from_dict(item, default_source=default_source)
            if issue.file_path is None:
                issue.file_path = default_file
            issues.append(issue)
        return issues

    def _load_json(self, response_text: str) -> dict | list | None:
        text = response_text.strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
        if fenced:
            try:
                return json.loads(fenced.group(1).strip())
            except json.JSONDecodeError:
                return None
        return None
