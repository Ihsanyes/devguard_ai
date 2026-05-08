from __future__ import annotations

import re
from pathlib import Path

from core.file_utils import is_test_file
from core.issues import Issue, Severity

CSRF_EXEMPT_RE = re.compile(r"@csrf_exempt")
ALLOW_ANY_RE = re.compile(r"permission_classes\s*=\s*\[?\s*(?:permissions\.)?AllowAny")
MUTATING_METHOD_RE = re.compile(r"\bdef\s+(post|put|patch|delete)\s*\(")


class DjangoAuthChecker:
    source = "django.auth"

    def analyze(self, path: Path, code: str, project_root: Path) -> list[Issue]:
        if path.suffix != ".py" or is_test_file(path):
            return []

        issues: list[Issue] = []
        for index, line in enumerate(code.splitlines(), start=1):
            if line.strip().startswith("@csrf_exempt"):
                issues.append(
                    Issue(
                        severity=Severity.HIGH,
                        issue_type="CSRF protection disabled",
                        message="csrf_exempt decorator detected",
                        file_path=str(path),
                        line=index,
                        reason="Disabling CSRF protection on views can expose authenticated users to forged requests.",
                        recommendation="Remove csrf_exempt or replace it with a narrow, authenticated, token-protected API flow.",
                        source=self.source,
                    )
                )

        if ALLOW_ANY_RE.search(code) and MUTATING_METHOD_RE.search(code):
            issues.append(
                Issue(
                    severity=Severity.HIGH,
                    issue_type="Unsafe anonymous write access",
                    message="AllowAny used with mutating view methods",
                    file_path=str(path),
                    line=_line_for_match(code, ALLOW_ANY_RE),
                    reason="AllowAny on POST/PUT/PATCH/DELETE endpoints can permit anonymous data changes.",
                    recommendation="Use IsAuthenticated or a custom permission class for mutating endpoints.",
                    source=self.source,
                )
            )
        return issues


def _line_for_match(code: str, pattern: re.Pattern[str]) -> int | None:
    match = pattern.search(code)
    if not match:
        return None
    return code[: match.start()].count("\n") + 1
