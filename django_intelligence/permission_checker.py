from __future__ import annotations

import ast
import re
from pathlib import Path

from django_intelligence.ast_helpers import class_base_names, last_name
from core.file_utils import is_test_file
from core.issues import Issue, Severity

DRF_VIEW_RE = re.compile(
    r"class\s+\w+\((?:[^)]*\bAPIView\b|[^)]*\bViewSet\b|"
    r"[^)]*\bModelViewSet\b)[^)]*\):"
)
PERMISSION_RE = re.compile(r"\b(permission_classes|get_permissions)\b")

DRF_VIEW_BASES = {
    "APIView",
    "CreateAPIView",
    "DestroyAPIView",
    "GenericAPIView",
    "GenericViewSet",
    "ListAPIView",
    "ListCreateAPIView",
    "ModelViewSet",
    "ReadOnlyModelViewSet",
    "RetrieveAPIView",
    "RetrieveDestroyAPIView",
    "RetrieveUpdateAPIView",
    "RetrieveUpdateDestroyAPIView",
    "UpdateAPIView",
    "ViewSet",
}
PERMISSION_REASON = (
    "Relying on global DRF defaults can make endpoint authorization unclear "
    "and risky during refactors."
)
PERMISSION_RECOMMENDATION = (
    "Declare permission_classes or implement get_permissions() on this view."
)


class DjangoPermissionChecker:
    source = "django.permissions"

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
            if not isinstance(node, ast.ClassDef):
                continue
            if (
                not _is_drf_view_class(node)
                or _class_has_permission_policy(node)
            ):
                continue
            issues.append(
                Issue(
                    severity=Severity.MEDIUM,
                    issue_type="Missing explicit permission policy",
                    message="DRF view has no explicit permission_classes",
                    file_path=str(path),
                    line=node.lineno,
                    reason=PERMISSION_REASON,
                    recommendation=PERMISSION_RECOMMENDATION,
                    source=self.source,
                )
            )
        return issues

    def _analyze_regex(self, path: Path, code: str) -> list[Issue]:
        if not DRF_VIEW_RE.search(code) or PERMISSION_RE.search(code):
            return []

        match = DRF_VIEW_RE.search(code)
        if match is None:
            return []
        line_number = code[: match.start()].count("\n") + 1
        return [
            Issue(
                severity=Severity.MEDIUM,
                issue_type="Missing explicit permission policy",
                message="DRF view has no explicit permission_classes",
                file_path=str(path),
                line=line_number,
                reason=PERMISSION_REASON,
                recommendation=PERMISSION_RECOMMENDATION,
                source=self.source,
            )
        ]


def _is_drf_view_class(node: ast.ClassDef) -> bool:
    bases = class_base_names(node)
    if bases & DRF_VIEW_BASES:
        return True
    return any(
        (last_name(base) or "").endswith("ViewSet") for base in node.bases
    )


def _class_has_permission_policy(node: ast.ClassDef) -> bool:
    for statement in node.body:
        if (
            isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef))
            and statement.name == "get_permissions"
        ):
            return True
        if isinstance(statement, ast.Assign) and any(
            _is_permission_classes_target(target)
            for target in statement.targets
        ):
            return True
        if (
            isinstance(statement, ast.AnnAssign)
            and _is_permission_classes_target(statement.target)
        ):
            return True
    return False


def _is_permission_classes_target(node: ast.AST) -> bool:
    return isinstance(node, ast.Name) and node.id == "permission_classes"
