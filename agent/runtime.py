from __future__ import annotations

from pathlib import Path

from agent.config import Settings
from ai_engine.context_manager import ContextManager
from analyzers.ai_analyzer import AIAnalyzer
from analyzers.static_pipeline import StaticAnalyzerPipeline
from analyzers.traceback_analyzer import TracebackAnalyzer
from core.file_utils import discover_source_files, read_text_limited, should_analyze_path
from core.issues import Issue, IssueFilter, dedupe_issues, sort_issues
from django_intelligence.auth_checker import DjangoAuthChecker
from django_intelligence.permission_checker import DjangoPermissionChecker
from django_intelligence.queryset_checker import DjangoQuerysetChecker
from django_intelligence.serializer_checker import DjangoSerializerChecker
from outputs.terminal_output import TerminalOutput
from react_intelligence.api_checker import ReactApiChecker
from react_intelligence.hook_checker import ReactHookChecker
from react_intelligence.render_checker import ReactRenderChecker
from watcher.file_watcher import ProjectFileWatcher


class DevGuardAgent:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.output = TerminalOutput(settings.project_root, settings.issue_filter)
        self.issue_filter = IssueFilter(settings.issue_filter)
        self.context_manager = ContextManager(settings)
        self.static_pipeline = StaticAnalyzerPipeline(settings)
        self.ai_analyzer = AIAnalyzer(settings, self.context_manager)
        self.traceback_analyzer = TracebackAnalyzer(settings, self.context_manager)
        self.framework_checkers = [
            DjangoQuerysetChecker(),
            DjangoSerializerChecker(),
            DjangoAuthChecker(),
            DjangoPermissionChecker(),
            ReactHookChecker(),
            ReactRenderChecker(),
            ReactApiChecker(),
        ]

    def watch(self) -> None:
        self.output.print_startup(self.static_pipeline.tool_status())
        watcher = ProjectFileWatcher(self.settings, self.analyze_file)
        watcher.start()

    def analyze_project_once(self) -> list[Issue]:
        self.output.print_startup(self.static_pipeline.tool_status(), watching=False)
        all_issues: list[Issue] = []
        for path in discover_source_files(
            self.settings.project_root,
            self.settings.source_extensions,
            self.settings.ignored_dirs,
        ):
            all_issues.extend(self.analyze_file(path, event_type="scan"))
        return all_issues

    def analyze_traceback_text(self, traceback_text: str) -> list[Issue]:
        issues = self.traceback_analyzer.analyze(traceback_text)
        self.output.print_issues(sort_issues(dedupe_issues(issues)))
        return issues

    def analyze_file(self, path: Path, event_type: str = "modified") -> list[Issue]:
        if event_type == "deleted":
            self.output.print_deleted(path)
            return []

        if not should_analyze_path(
            path,
            self.settings.project_root,
            self.settings.source_extensions,
            self.settings.ignored_dirs,
        ):
            return []

        if not path.exists() or not path.is_file():
            return []

        self.output.print_event(path, event_type)
        code = read_text_limited(path, self.settings.max_file_bytes)

        issues: list[Issue] = []
        issues.extend(self.static_pipeline.analyze(path))
        issues.extend(self._run_framework_checks(path, code))
        issues.extend(self.ai_analyzer.analyze(path, code, issues))

        final_issues = self.issue_filter.filter(sort_issues(dedupe_issues(issues)))
        self.output.print_issues(final_issues)
        return final_issues

    def _run_framework_checks(self, path: Path, code: str) -> list[Issue]:
        issues: list[Issue] = []
        for checker in self.framework_checkers:
            issues.extend(checker.analyze(path, code, self.settings.project_root))
        return issues
