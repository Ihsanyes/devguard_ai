from __future__ import annotations

import ast
import re
from pathlib import Path

from django_intelligence.ast_helpers import class_base_names
from core.file_utils import is_test_file
from core.issues import Issue, Severity

MODEL_SERIALIZER_RE = re.compile(
    r"class\s+\w+\(.*ModelSerializer.*\):",
    re.DOTALL,
)
FIELDS_ALL_RE = re.compile(r"fields\s*=\s*['\"]__all__['\"]")
SERIALIZER_REASON = (
    "Using fields='__all__' can accidentally expose sensitive model fields "
    "through APIs."
)
SERIALIZER_RECOMMENDATION = (
    "Declare an explicit fields tuple and mark sensitive or server-owned "
    "fields read_only/write_only as appropriate."
)


class DjangoSerializerChecker:
    source = "django.serializer"

    def analyze(
        self,
        path: Path,
        code: str,
        project_root: Path,
    ) -> list[Issue]:
        if path.suffix != ".py" or is_test_file(path):
            return []

        try:
            tree = ast.parse(code)
        except SyntaxError:
            return self._analyze_regex(path, code)

        return self._analyze_ast(path, tree)

    def _analyze_ast(self, path: Path, tree: ast.AST) -> list[Issue]:
        issues: list[Issue] = []
        for node in ast.walk(tree):
            if (
                not isinstance(node, ast.ClassDef)
                or "ModelSerializer" not in class_base_names(node)
            ):
                continue
            line_number = _meta_fields_all_line(node)
            if line_number is None:
                continue
            issues.append(
                Issue(
                    severity=Severity.MEDIUM,
                    issue_type="Serializer field exposure",
                    message="ModelSerializer exposes all model fields",
                    file_path=str(path),
                    line=line_number,
                    reason=SERIALIZER_REASON,
                    recommendation=SERIALIZER_RECOMMENDATION,
                    source=self.source,
                )
            )
        return issues

    def _analyze_regex(self, path: Path, code: str) -> list[Issue]:
        if "serializer" not in path.name.lower():
            return []
        if (
            not MODEL_SERIALIZER_RE.search(code)
            or not FIELDS_ALL_RE.search(code)
        ):
            return []

        line_number = _line_for_pattern(code, FIELDS_ALL_RE)
        return [
            Issue(
                severity=Severity.MEDIUM,
                issue_type="Serializer field exposure",
                message="ModelSerializer exposes all model fields",
                file_path=str(path),
                line=line_number,
                reason=SERIALIZER_REASON,
                recommendation=SERIALIZER_RECOMMENDATION,
                source=self.source,
            )
        ]


def _line_for_pattern(code: str, pattern: re.Pattern[str]) -> int | None:
    match = pattern.search(code)
    if not match:
        return None
    return code[: match.start()].count("\n") + 1


def _meta_fields_all_line(node: ast.ClassDef) -> int | None:
    for statement in node.body:
        if not isinstance(statement, ast.ClassDef) or statement.name != "Meta":
            continue
        for meta_statement in statement.body:
            value: ast.AST | None = None
            if isinstance(meta_statement, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "fields"
                for target in meta_statement.targets
            ):
                value = meta_statement.value
            elif (
                isinstance(meta_statement, ast.AnnAssign)
                and isinstance(meta_statement.target, ast.Name)
                and meta_statement.target.id == "fields"
            ):
                value = meta_statement.value
            if _is_all_fields_value(value):
                return getattr(meta_statement, "lineno", None)
    return None


def _is_all_fields_value(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and node.value == "__all__"
