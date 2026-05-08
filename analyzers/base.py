from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from core.issues import Issue


@dataclass(slots=True)
class AnalyzerOutcome:
    tool: str
    issues: list[Issue] = field(default_factory=list)
    skipped: bool = False
    message: str = ""


class BaseAnalyzer:
    tool_name = "analyzer"
    supported_extensions: tuple[str, ...] = ()

    def supports(self, path: Path) -> bool:
        return not self.supported_extensions or path.suffix.lower() in self.supported_extensions

    def analyze(self, path: Path) -> AnalyzerOutcome:
        raise NotImplementedError

