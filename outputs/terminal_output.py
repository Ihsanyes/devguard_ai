from __future__ import annotations

from pathlib import Path
from threading import RLock

from core.cache import CacheStats
from core.file_utils import relative_to_root
from core.issues import Issue, IssueFilter, IssueFilterSettings
from outputs.formatter import format_issue


class TerminalOutput:
    def __init__(
        self,
        project_root: Path,
        issue_filter_settings: IssueFilterSettings | None = None,
    ) -> None:
        self.project_root = project_root
        self.issue_filter = IssueFilter(issue_filter_settings)
        self._lock = RLock()

    def print_startup(self, tool_status: dict[str, str], watching: bool = True) -> None:
        with self._lock:
            mode = "Watching" if watching else "Scanning"
            print(f"\n{mode}: {self.project_root}")
            if tool_status:
                status = ", ".join(f"{tool}={state}" for tool, state in tool_status.items())
                print(f"Static tools: {status}")
            print(f"Issue filters: {self.issue_filter.describe()}")
            print()

    def print_event(self, path: Path, event_type: str) -> None:
        with self._lock:
            print(f"--- {event_type.upper()} {relative_to_root(path, self.project_root)}")

    def print_deleted(self, path: Path) -> None:
        with self._lock:
            print(f"--- DELETED {relative_to_root(path, self.project_root)}")

    def print_analysis(self, path: Path, event_type: str, issues: list[Issue]) -> None:
        with self._lock:
            print(f"--- {event_type.upper()} {relative_to_root(path, self.project_root)}")
            self._print_issues_unlocked(issues)

    def print_issues(self, issues: list[Issue]) -> None:
        with self._lock:
            self._print_issues_unlocked(issues)

    def print_cache_stats(self, stats: CacheStats) -> None:
        with self._lock:
            print(f"Cache: {stats.summary()}\n")

    def _print_issues_unlocked(self, issues: list[Issue]) -> None:
        result = self.issue_filter.apply(issues)
        if not result.visible:
            print("No actionable issues found.\n")
            if result.suppressed_count and self.issue_filter.settings.show_filter_summary:
                print(f"Filtered {result.suppressed_count} low/noisy issue(s).\n")
            return
        for issue in result.visible:
            print(format_issue(issue, self.project_root))
            print()
        if result.suppressed_count and self.issue_filter.settings.show_filter_summary:
            print(f"Filtered {result.suppressed_count} low/noisy issue(s).\n")
