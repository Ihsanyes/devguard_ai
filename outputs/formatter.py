from __future__ import annotations

from pathlib import Path

from core.file_utils import relative_to_root
from core.issues import Issue


def format_issue(issue: Issue, root: Path | None = None) -> str:
    location = issue.file_path or "unknown"
    if root and issue.file_path:
        location = relative_to_root(Path(issue.file_path), root)
    if issue.line:
        location = f"{location}:{issue.line}"
        if issue.column:
            location = f"{location}:{issue.column}"

    parts = [
        f"[{issue.severity.value}] {issue.message or issue.issue_type}",
        f"Source: {issue.source}",
        f"File: {location}",
    ]
    if issue.reason:
        parts.extend(["", "Reason:", issue.reason])
    if issue.recommendation:
        parts.extend(["", "Suggested Fix:", issue.recommendation])
    if issue.code_suggestion:
        parts.extend(["", "Suggested Code:", issue.code_suggestion])
    return "\n".join(parts)

