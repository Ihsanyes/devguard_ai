from __future__ import annotations

import re
from pathlib import Path

from core.file_utils import is_test_file
from core.issues import Issue, Severity

REACT_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx"}
LOCAL_STORAGE_TOKEN_RE = re.compile(r"localStorage\.(?:getItem|setItem)\s*\(\s*['\"][^'\"]*(?:token|jwt|secret)", re.I)
FETCH_RE = re.compile(r"\bfetch\s*\(")
ABORT_RE = re.compile(r"AbortController")


class ReactApiChecker:
    source = "react.api"

    def analyze(self, path: Path, code: str, project_root: Path) -> list[Issue]:
        if path.suffix.lower() not in REACT_EXTENSIONS or is_test_file(path):
            return []

        issues: list[Issue] = []
        for index, line in enumerate(code.splitlines(), start=1):
            if LOCAL_STORAGE_TOKEN_RE.search(line):
                issues.append(
                    Issue(
                        severity=Severity.MEDIUM,
                        issue_type="Token stored in localStorage",
                        message="Token access through localStorage detected",
                        file_path=str(path),
                        line=index,
                        reason="Tokens in localStorage are exposed to JavaScript and are easier to steal through XSS.",
                        recommendation="Prefer httpOnly secure cookies or a short-lived token strategy with strong XSS controls.",
                        source=self.source,
                    )
                )

        if "useEffect" in code and FETCH_RE.search(code) and not ABORT_RE.search(code):
            issues.append(
                Issue(
                    severity=Severity.LOW,
                    issue_type="Fetch without cancellation",
                    message="fetch inside effect may update state after unmount",
                    file_path=str(path),
                    line=_line_for_pattern(code, FETCH_RE),
                    reason="Long-running requests can resolve after the component unmounts and cause stale updates.",
                    recommendation="Use AbortController or guard state updates during effect cleanup.",
                    source=self.source,
                )
            )
        return issues


def _line_for_pattern(code: str, pattern: re.Pattern[str]) -> int | None:
    match = pattern.search(code)
    if not match:
        return None
    return code[: match.start()].count("\n") + 1
