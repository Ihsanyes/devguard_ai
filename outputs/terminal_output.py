from __future__ import annotations

from pathlib import Path

from core.file_utils import relative_to_root
from core.issues import Issue
from outputs.formatter import format_issue


class TerminalOutput:
    def __init__(self, project_root: Path) -> None:
        self.project_root = project_root

    def print_startup(self, tool_status: dict[str, str], watching: bool = True) -> None:
        mode = "Watching" if watching else "Scanning"
        print(f"\n{mode}: {self.project_root}")
        if tool_status:
            status = ", ".join(f"{tool}={state}" for tool, state in tool_status.items())
            print(f"Static tools: {status}")
        print()

    def print_event(self, path: Path, event_type: str) -> None:
        print(f"--- {event_type.upper()} {relative_to_root(path, self.project_root)}")

    def print_deleted(self, path: Path) -> None:
        print(f"--- DELETED {relative_to_root(path, self.project_root)}")

    def print_issues(self, issues: list[Issue]) -> None:
        if not issues:
            print("No issues found.\n")
            return
        for issue in issues:
            print(format_issue(issue, self.project_root))
            print()

