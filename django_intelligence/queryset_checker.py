from __future__ import annotations

import re
from pathlib import Path

from core.file_utils import is_test_file
from core.issues import Issue, Severity

RAW_SQL_RE = re.compile(r"\b(?:connection\.cursor\(\)\.execute|cursor\.execute|\.raw)\s*\(")
SQL_INTERPOLATION_RE = re.compile(r"(?:cursor\.execute|\.raw)\s*\([^)]*(?:%|\.format\(|f['\"])", re.DOTALL)
LOOP_RE = re.compile(r"^(?P<indent>\s*)for\s+\w+\s+in\s+.+:", re.MULTILINE)
QUERY_IN_LOOP_RE = re.compile(r"\.objects\.(?:get|filter|all)\s*\(")


class DjangoQuerysetChecker:
    source = "django.queryset"

    def analyze(self, path: Path, code: str, project_root: Path) -> list[Issue]:
        if path.suffix != ".py" or is_test_file(path):
            return []

        issues: list[Issue] = []
        for line_number, line in enumerate(code.splitlines(), start=1):
            if RAW_SQL_RE.search(line):
                interpolated = bool(SQL_INTERPOLATION_RE.search(code[max(0, code.find(line) - 200): code.find(line) + 500]))
                issues.append(
                    Issue(
                        severity=Severity.HIGH if interpolated else Severity.MEDIUM,
                        issue_type="Possible SQL injection",
                        message="Raw SQL execution detected",
                        file_path=str(path),
                        line=line_number,
                        reason="Raw SQL is harder to validate and can become injectable if user input reaches the query.",
                        recommendation="Prefer Django ORM filters. If raw SQL is unavoidable, use parameterized queries.",
                        source=self.source,
                    )
                )

        issues.extend(self._detect_query_in_loop(path, code))
        return issues

    def _detect_query_in_loop(self, path: Path, code: str) -> list[Issue]:
        lines = code.splitlines()
        issues: list[Issue] = []
        for index, line in enumerate(lines):
            match = LOOP_RE.match(line)
            if not match:
                continue
            indent = len(match.group("indent"))
            for inner_index in range(index + 1, min(index + 8, len(lines))):
                inner = lines[inner_index]
                if not inner.strip():
                    continue
                if len(inner) - len(inner.lstrip()) <= indent:
                    break
                if QUERY_IN_LOOP_RE.search(inner):
                    issues.append(
                        Issue(
                            severity=Severity.MEDIUM,
                            issue_type="Potential N+1 query",
                            message="Database query inside a loop",
                            file_path=str(path),
                            line=inner_index + 1,
                            reason="A query executed per loop iteration can cause N+1 database performance problems.",
                            recommendation="Use select_related(), prefetch_related(), annotate(), or bulk-load the related data before the loop.",
                            source=self.source,
                        )
                    )
                    break
        return issues
