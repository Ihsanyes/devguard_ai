from __future__ import annotations

from agent.config import Settings


class CodexClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.is_configured = bool(settings.openai_api_key)

    def complete(self, system_prompt: str, user_prompt: str) -> str | None:
        if not self.is_configured:
            return None

        try:
            from openai import OpenAI
        except ImportError:
            return None

        client = OpenAI(api_key=self.settings.openai_api_key)

        try:
            response = client.responses.create(
                model=self.settings.openai_model,
                input=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            output_text = getattr(response, "output_text", None)
            if output_text:
                return str(output_text)
        except Exception:
            pass

        try:
            response = client.chat.completions.create(
                model=self.settings.openai_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
            )
            return response.choices[0].message.content
        except Exception:
            return None

