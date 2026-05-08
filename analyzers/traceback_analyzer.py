from __future__ import annotations

from agent.config import Settings
from ai_engine.codex_client import CodexClient
from ai_engine.context_manager import ContextManager
from ai_engine.prompt_builder import PromptBuilder
from ai_engine.response_parser import ResponseParser
from core.issues import Issue, Severity


class TracebackAnalyzer:
    def __init__(self, settings: Settings, context_manager: ContextManager) -> None:
        self.settings = settings
        self.context_manager = context_manager
        self.client = CodexClient(settings)
        self.prompt_builder = PromptBuilder(settings)
        self.parser = ResponseParser()

    def analyze(self, traceback_text: str) -> list[Issue]:
        related = self.context_manager.context_for_traceback(traceback_text)
        if self.settings.enable_ai and self.client.is_configured:
            system_prompt, user_prompt = self.prompt_builder.for_traceback(traceback_text, related)
            response_text = self.client.complete(system_prompt, user_prompt)
            if response_text:
                return self.parser.parse_issues(response_text, default_source="traceback.ai")

        return [
            Issue(
                severity=Severity.MEDIUM,
                issue_type="Traceback",
                message=_last_traceback_line(traceback_text),
                reason="AI traceback analysis is disabled or not configured.",
                recommendation="Enable DEVGUARD_OPENAI_API_KEY for root-cause analysis, or inspect the final traceback frame manually.",
                source="traceback",
            )
        ]


def _last_traceback_line(traceback_text: str) -> str:
    lines = [line.strip() for line in traceback_text.splitlines() if line.strip()]
    return lines[-1] if lines else "Traceback provided"

