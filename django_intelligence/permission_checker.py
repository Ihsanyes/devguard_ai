from __future__ import annotations

import re
from pathlib import Path

from core.file_utils import is_test_file
from core.issues import Issue, Severity

DRF_VIEW_RE = re.compile(r"class\s+\w+\((?:[^)]*\bAPIView\b|[^)]*\bViewSet\b|[^)]*\bModelViewSet\b)[^)]*\):")
PERMISSION_RE = re.compile(r"\b(permission_classes|get_permissions)\b")


class DjangoPermissionChecker:
    source = "django.permissions"

    def analyze(self, path: Path, code: str, project_root: Path) -> list[Issue]:
        if path.suffix != ".py" or is_test_file(path):
            return []
        if not DRF_VIEW_RE.search(code) or PERMISSION_RE.search(code):
            return []

        line_number = code[: DRF_VIEW_RE.search(code).start()].count("\n") + 1  # type: ignore[union-attr]
        return [
            Issue(
                severity=Severity.MEDIUM,
                issue_type="Missing explicit permission policy",
                message="DRF view has no explicit permission_classes",
                file_path=str(path),
                line=line_number,
                reason="Relying on global DRF defaults can make endpoint authorization unclear and risky during refactors.",
                recommendation="Declare permission_classes or implement get_permissions() on this view.",
                source=self.source,
            )
        ]
