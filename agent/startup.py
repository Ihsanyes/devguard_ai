from __future__ import annotations

from agent.config import Settings


def prepare_runtime(settings: Settings) -> None:
    settings.logs_dir.mkdir(parents=True, exist_ok=True)


def startup_message(settings: Settings) -> str:
    ai_status = "enabled" if settings.enable_ai and settings.openai_api_key else "disabled"
    return "\n".join(
        [
            "DevGuard AI",
            f"Project: {settings.project_root}",
            f"AI: {ai_status} ({settings.openai_model})",
            f"Analyzers: {', '.join(settings.enabled_static_analyzers)}",
            "Press Ctrl+C to stop watching.",
        ]
    )

