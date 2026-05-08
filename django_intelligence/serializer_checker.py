from __future__ import annotations

import re
from pathlib import Path

from core.file_utils import is_test_file
from core.issues import Issue, Severity

MODEL_SERIALIZER_RE = re.compile(r"class\s+\w+\(.*ModelSerializer.*\):", re.DOTALL)
FIELDS_ALL_RE = re.compile(r"fields\s*=\s*['\"]__all__['\"]")


class DjangoSerializerChecker:
    source = "django.serializer"

    def analyze(self, path: Path, code: str, project_root: Path) -> list[Issue]:
        if path.suffix != ".py" or is_test_file(path) or "serializer" not in path.name.lower():
            return []
        if not MODEL_SERIALIZER_RE.search(code) or not FIELDS_ALL_RE.search(code):
            return []

        line_number = _line_for_pattern(code, FIELDS_ALL_RE)
        return [
            Issue(
                severity=Severity.MEDIUM,
                issue_type="Serializer field exposure",
                message="ModelSerializer exposes all model fields",
                file_path=str(path),
                line=line_number,
                reason="Using fields='__all__' can accidentally expose sensitive model fields through APIs.",
                recommendation="Declare an explicit fields tuple and mark sensitive or server-owned fields read_only/write_only as appropriate.",
                source=self.source,
            )
        ]


def _line_for_pattern(code: str, pattern: re.Pattern[str]) -> int | None:
    match = pattern.search(code)
    if not match:
        return None
    return code[: match.start()].count("\n") + 1
