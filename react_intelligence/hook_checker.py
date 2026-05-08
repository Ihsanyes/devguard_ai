from __future__ import annotations

import re
from pathlib import Path

from core.file_utils import is_test_file
from core.issues import Issue, Severity

REACT_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx"}
ASYNC_EFFECT_RE = re.compile(r"useEffect\s*\(\s*async\b")
USE_EFFECT_RE = re.compile(r"useEffect\s*\(")


class ReactHookChecker:
    source = "react.hooks"

    def analyze(self, path: Path, code: str, project_root: Path) -> list[Issue]:
        if path.suffix.lower() not in REACT_EXTENSIONS or is_test_file(path):
            return []

        issues: list[Issue] = []
        for index, line in enumerate(code.splitlines(), start=1):
            if ASYNC_EFFECT_RE.search(line):
                issues.append(
                    Issue(
                        severity=Severity.MEDIUM,
                        issue_type="Async useEffect callback",
                        message="useEffect callback is async",
                        file_path=str(path),
                        line=index,
                        reason="React expects useEffect to return nothing or a cleanup function, not a Promise.",
                        recommendation="Define an inner async function inside useEffect and call it synchronously.",
                        source=self.source,
                    )
                )

        issues.extend(self._missing_dependency_array(path, code))
        return issues

    def _missing_dependency_array(self, path: Path, code: str) -> list[Issue]:
        issues: list[Issue] = []
        lines = code.splitlines()
        for index, line in enumerate(lines):
            if not USE_EFFECT_RE.search(line):
                continue
            block = "\n".join(lines[index : min(index + 20, len(lines))])
            if "useEffect" in block and re.search(r"\}\s*,\s*\[", block) is None:
                issues.append(
                    Issue(
                        severity=Severity.MEDIUM,
                        issue_type="Missing useEffect dependency array",
                        message="useEffect appears to run after every render",
                        file_path=str(path),
                        line=index + 1,
                        reason="Effects without dependency arrays rerun after every render and can trigger repeated API calls or state churn.",
                        recommendation="Add a dependency array or move the logic into an event handler if it should not run as an effect.",
                        source=self.source,
                    )
                )
        return issues
