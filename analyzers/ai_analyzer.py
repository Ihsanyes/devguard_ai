from __future__ import annotations

from pathlib import Path

from agent.config import Settings
from ai_engine.codex_client import CodexClient
from ai_engine.context_manager import ContextManager
from ai_engine.prompt_builder import PromptBuilder
from ai_engine.response_parser import ResponseParser
from core.issues import Issue


class AIAnalyzer:
    def __init__(self, settings: Settings, context_manager: ContextManager) -> None:
        self.settings = settings
        self.context_manager = context_manager
        self.client = CodexClient(settings)
        self.prompt_builder = PromptBuilder(settings)
        self.parser = ResponseParser()

    def analyze(self, path: Path, code: str, static_issues: list[Issue]) -> list[Issue]:
        if not self.settings.enable_ai or not self.client.is_configured:
            return []

        context = self.context_manager.build_context(path)
        system_prompt, user_prompt = self.prompt_builder.for_code_review(
            path=path,
            code=code,
            context=context,
            static_issues=static_issues,
        )
        response_text = self.client.complete(system_prompt, user_prompt)
        if not response_text:
            return []
        return self.parser.parse_issues(response_text, default_file=str(path), default_source="ai")

