from __future__ import annotations

import asyncio
import json
from dataclasses import asdict
from pathlib import Path
from typing import Awaitable, Callable

from agent.config import Settings
from ai_engine.context_manager import ContextManager
from analyzers.ai_analyzer import AIAnalyzer
from analyzers.static_pipeline import StaticAnalyzerPipeline
from analyzers.traceback_analyzer import TracebackAnalyzer
from core.cache import CACHE_ENGINE_VERSION, AnalysisCache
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
        self.cache = AnalysisCache(settings.project_root, settings.cache)
        self.context_manager = ContextManager(settings)
        self.static_pipeline = StaticAnalyzerPipeline(settings, self.cache)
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
        watcher = ProjectFileWatcher(self.settings, self.analyze_file_async)
        watcher.start()

    def analyze_project_once(self) -> list[Issue]:
        return asyncio.run(self.analyze_project_once_async())

    async def analyze_project_once_async(self) -> list[Issue]:
        self.output.print_startup(self.static_pipeline.tool_status(), watching=False)
        files = discover_source_files(
            self.settings.project_root,
            self.settings.source_extensions,
            self.settings.ignored_dirs,
        )
        semaphore = asyncio.Semaphore(max(1, self.settings.max_concurrent_file_analyses))

        async def analyze_with_limit(path: Path) -> list[Issue]:
            async with semaphore:
                return await self.analyze_file_async(path, event_type="scan")

        results = await asyncio.gather(*(analyze_with_limit(path) for path in files))
        self.output.print_cache_stats(self.cache.stats)
        return [issue for issues in results for issue in issues]

    def analyze_traceback_text(self, traceback_text: str) -> list[Issue]:
        issues = self.traceback_analyzer.analyze(traceback_text)
        self.output.print_issues(sort_issues(dedupe_issues(issues)))
        return issues

    def analyze_file(self, path: Path, event_type: str = "modified") -> list[Issue]:
        return asyncio.run(self.analyze_file_async(path, event_type))

    async def analyze_file_async(self, path: Path, event_type: str = "modified") -> list[Issue]:
        if event_type == "deleted":
            self.cache.invalidate_path(path)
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

        file_hash = await asyncio.to_thread(self.cache.file_hash, path)
        unchanged = self.cache.note_file(path, file_hash)
        final_signature = self._final_signature()
        if unchanged:
            cached_final = self.cache.get_stage(path, file_hash, "final", final_signature)
            if cached_final is not None:
                self.output.print_analysis(path, event_type, cached_final)
                return cached_final

        code: str | None = None

        async def read_code_once() -> str:
            nonlocal code
            if code is None:
                code = await asyncio.to_thread(
                    read_text_limited,
                    path,
                    self.settings.max_file_bytes,
                )
            return code

        static_task = asyncio.create_task(
            self.static_pipeline.analyze_async(path, file_hash=file_hash)
        )
        framework_task = asyncio.create_task(
            self._run_framework_analysis(path, file_hash, read_code_once)
        )
        static_issues, framework_issues = await asyncio.gather(static_task, framework_task)

        pre_ai_issues = [*static_issues, *framework_issues]
        ai_issues = await self._run_ai_analysis(path, file_hash, read_code_once, pre_ai_issues)

        final_issues = self.issue_filter.filter(
            sort_issues(dedupe_issues([*pre_ai_issues, *ai_issues]))
        )
        self.cache.store_stage(path, file_hash, "final", final_signature, final_issues)
        self.output.print_analysis(path, event_type, final_issues)
        return final_issues

    async def _run_framework_analysis(
        self,
        path: Path,
        file_hash: str,
        read_code: Callable[[], Awaitable[str]],
    ) -> list[Issue]:
        stage = "framework"
        signature = self._framework_signature()
        cached = self.cache.get_stage(path, file_hash, stage, signature)
        if cached is not None:
            return cached

        code = await read_code()
        issues = await asyncio.to_thread(self._run_framework_checks, path, code)
        self.cache.store_stage(path, file_hash, stage, signature, issues)
        return issues

    async def _run_ai_analysis(
        self,
        path: Path,
        file_hash: str,
        read_code: Callable[[], Awaitable[str]],
        issues: list[Issue],
    ) -> list[Issue]:
        if not self.settings.enable_ai:
            return []
        stage = "ai"
        signature = self._ai_signature(issues)
        cached = self.cache.get_stage(path, file_hash, stage, signature)
        if cached is not None:
            return cached

        code = await read_code()
        try:
            ai_issues = await asyncio.wait_for(
                asyncio.to_thread(self.ai_analyzer.analyze, path, code, issues),
                timeout=self.settings.ai_timeout_seconds,
            )
            self.cache.store_stage(path, file_hash, stage, signature, ai_issues)
            return ai_issues
        except TimeoutError:
            return []
        except Exception:
            return []

    def _run_framework_checks(self, path: Path, code: str) -> list[Issue]:
        issues: list[Issue] = []
        for checker in self.framework_checkers:
            issues.extend(checker.analyze(path, code, self.settings.project_root))
        return issues

    def _framework_signature(self) -> str:
        payload = {
            "cache_engine": CACHE_ENGINE_VERSION,
            "stage": "framework",
            "checkers": [checker.__class__.__name__ for checker in self.framework_checkers],
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":"))

    def _ai_signature(self, issues: list[Issue]) -> str:
        payload = {
            "cache_engine": CACHE_ENGINE_VERSION,
            "stage": "ai",
            "model": self.settings.openai_model,
            "pre_ai_issues": self.cache.issue_signature(issues),
            "related_file_limit": self.settings.related_file_limit,
            "related_context_bytes": self.settings.related_context_bytes,
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":"))

    def _final_signature(self) -> str:
        payload = {
            "cache_engine": CACHE_ENGINE_VERSION,
            "stage": "final",
            "static": self.static_pipeline.cache_signature(),
            "framework": self._framework_signature(),
            "ai_enabled": self.settings.enable_ai,
            "ai_model": self.settings.openai_model if self.settings.enable_ai else None,
            "filter": asdict(self.settings.issue_filter),
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
