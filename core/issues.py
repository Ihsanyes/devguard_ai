from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


SEVERITY_ORDER = {
    Severity.CRITICAL: 0,
    Severity.HIGH: 1,
    Severity.MEDIUM: 2,
    Severity.LOW: 3,
}


def normalize_severity(value: str | Severity | None) -> Severity:
    if isinstance(value, Severity):
        return value
    normalized = (value or "LOW").strip().upper()
    if normalized in {"ERROR", "FATAL"}:
        return Severity.HIGH
    if normalized in {"WARNING", "WARN"}:
        return Severity.MEDIUM
    if normalized in {"INFO", "INFORMATION"}:
        return Severity.LOW
    try:
        return Severity(normalized)
    except ValueError:
        return Severity.LOW


@dataclass(slots=True)
class Issue:
    severity: Severity
    issue_type: str
    message: str
    file_path: str | None = None
    line: int | None = None
    column: int | None = None
    reason: str = ""
    recommendation: str = ""
    code_suggestion: str | None = None
    source: str = "devguard"
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, payload: dict[str, Any], default_source: str = "ai") -> "Issue":
        return cls(
            severity=normalize_severity(payload.get("severity")),
            issue_type=str(payload.get("issue_type") or payload.get("type") or "Issue"),
            message=str(payload.get("message") or payload.get("explanation") or ""),
            file_path=payload.get("file_path") or payload.get("file"),
            line=_optional_int(payload.get("line")),
            column=_optional_int(payload.get("column")),
            reason=str(payload.get("reason") or payload.get("explanation") or ""),
            recommendation=str(payload.get("recommended_fix") or payload.get("recommendation") or ""),
            code_suggestion=payload.get("improved_code") or payload.get("code_suggestion"),
            source=str(payload.get("source") or default_source),
            metadata=dict(payload.get("metadata") or {}),
        )

    def dedupe_key(self) -> tuple[str, str | None, int | None, str]:
        return (self.source, self.file_path, self.line, self.message.strip().lower())


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def sort_issues(issues: list[Issue]) -> list[Issue]:
    return sorted(
        issues,
        key=lambda issue: (
            SEVERITY_ORDER.get(issue.severity, 99),
            issue.file_path or "",
            issue.line or 0,
            issue.source,
        ),
    )


def dedupe_issues(issues: list[Issue]) -> list[Issue]:
    seen: set[tuple[str, str | None, int | None, str]] = set()
    unique: list[Issue] = []
    for issue in issues:
        key = issue.dedupe_key()
        if key in seen:
            continue
        seen.add(key)
        unique.append(issue)
    return unique

