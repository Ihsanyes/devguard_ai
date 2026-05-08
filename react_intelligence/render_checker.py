from __future__ import annotations

import re
from pathlib import Path

from core.file_utils import is_test_file
from core.issues import Issue, Severity

REACT_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx"}
COMPONENT_RE = re.compile(r"(?:function\s+[A-Z]\w+|const\s+[A-Z]\w+\s*=\s*\([^)]*\)\s*=>)")
SETTER_RE = re.compile(r"\bset[A-Z]\w+\s*\(")


class ReactRenderChecker:
    source = "react.render"

    def analyze(self, path: Path, code: str, project_root: Path) -> list[Issue]:
        if path.suffix.lower() not in REACT_EXTENSIONS or is_test_file(path) or not COMPONENT_RE.search(code):
            return []

        lines = code.splitlines()
        issues: list[Issue] = []
        in_effect_or_handler = False
        before_return = True
        for index, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith(("useEffect(", "const handle", "function handle")):
                in_effect_or_handler = True
            if stripped.startswith("return"):
                before_return = False
            if before_return and not in_effect_or_handler and SETTER_RE.search(stripped):
                issues.append(
                    Issue(
                        severity=Severity.HIGH,
                        issue_type="State update during render",
                        message="State setter appears to run during render",
                        file_path=str(path),
                        line=index,
                        reason="Calling a state setter during render can cause infinite rerender loops.",
                        recommendation="Move the state update into useEffect, an event handler, or derived state.",
                        source=self.source,
                    )
                )
            if stripped.endswith("});") or stripped.endswith("}"):
                in_effect_or_handler = False
        return issues
