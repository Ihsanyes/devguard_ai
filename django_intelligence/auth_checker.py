from __future__ import annotations

import ast
import re
from pathlib import Path

from django_intelligence.ast_helpers import contains_name, last_name
from core.file_utils import is_test_file
from core.issues import Issue, Severity

CSRF_EXEMPT_RE = re.compile(r"@csrf_exempt")
ALLOW_ANY_RE = re.compile(
    r"permission_classes\s*=\s*\[?\s*(?:permissions\.)?AllowAny"
)
MUTATING_METHOD_RE = re.compile(r"\bdef\s+(post|put|patch|delete)\s*\(")

MUTATING_METHODS = {"delete", "patch", "post", "put"}
MUTATING_VIEWSET_ACTIONS = {"create", "destroy", "partial_update", "update"}
MUTATING_HTTP_METHODS = {"DELETE", "PATCH", "POST", "PUT"}
MUTATING_VIEWSET_BASES = {"ModelViewSet"}
CSRF_REASON = (
    "Disabling CSRF protection on views can expose authenticated users to "
    "forged requests."
)
CSRF_RECOMMENDATION = (
    "Remove csrf_exempt or replace it with a narrow, authenticated, "
    "token-protected API flow."
)
ALLOW_ANY_REASON = (
    "AllowAny on POST/PUT/PATCH/DELETE endpoints can permit anonymous data "
    "changes."
)
ALLOW_ANY_RECOMMENDATION = (
    "Use IsAuthenticated or a custom permission class for mutating endpoints."
)


class DjangoAuthChecker:
    source = "django.auth"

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
        csrf_exempt_names = _csrf_exempt_aliases(tree)
        allow_any_names = _allow_any_aliases(tree)
        issues: list[Issue] = []
        for node in ast.walk(tree):
            if isinstance(
                node,
                (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
            ):
                issues.extend(self._csrf_issues(path, node, csrf_exempt_names))
            if isinstance(node, ast.ClassDef) and _has_unsafe_allow_any_class(
                node,
                allow_any_names,
            ):
                issues.append(
                    self._unsafe_allow_any_issue(
                        path,
                        _allow_any_line(node, allow_any_names),
                    )
                )
            elif isinstance(
                node,
                (ast.FunctionDef, ast.AsyncFunctionDef),
            ) and _has_unsafe_allow_any_function(node, allow_any_names):
                issues.append(
                    self._unsafe_allow_any_issue(
                        path,
                        _allow_any_decorator_line(node, allow_any_names),
                    )
                )
        return issues

    def _analyze_regex(self, path: Path, code: str) -> list[Issue]:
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
                        reason=CSRF_REASON,
                        recommendation=CSRF_RECOMMENDATION,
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
                    reason=ALLOW_ANY_REASON,
                    recommendation=ALLOW_ANY_RECOMMENDATION,
                    source=self.source,
                )
            )
        return issues

    def _csrf_issues(
        self,
        path: Path,
        node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
        csrf_exempt_names: set[str],
    ) -> list[Issue]:
        issues: list[Issue] = []
        for decorator in node.decorator_list:
            if _decorator_contains_name(
                decorator,
                "csrf_exempt",
                csrf_exempt_names,
            ):
                issues.append(
                    Issue(
                        severity=Severity.HIGH,
                        issue_type="CSRF protection disabled",
                        message="csrf_exempt decorator detected",
                        file_path=str(path),
                        line=getattr(decorator, "lineno", None),
                        reason=CSRF_REASON,
                        recommendation=CSRF_RECOMMENDATION,
                        source=self.source,
                    )
                )
        return issues

    def _unsafe_allow_any_issue(self, path: Path, line: int | None) -> Issue:
        return Issue(
            severity=Severity.HIGH,
            issue_type="Unsafe anonymous write access",
            message="AllowAny used with mutating view methods",
            file_path=str(path),
            line=line,
            reason=ALLOW_ANY_REASON,
            recommendation=ALLOW_ANY_RECOMMENDATION,
            source=self.source,
        )


def _line_for_match(code: str, pattern: re.Pattern[str]) -> int | None:
    match = pattern.search(code)
    if not match:
        return None
    return code[: match.start()].count("\n") + 1


def _allow_any_aliases(tree: ast.AST) -> set[str]:
    aliases = {"AllowAny"}
    for node in ast.walk(tree):
        if (
            not isinstance(node, ast.ImportFrom)
            or node.module != "rest_framework.permissions"
        ):
            continue
        for alias in node.names:
            if alias.name == "AllowAny":
                aliases.add(alias.asname or alias.name)
    return aliases


def _csrf_exempt_aliases(tree: ast.AST) -> set[str]:
    aliases = {"csrf_exempt"}
    for node in ast.walk(tree):
        if (
            not isinstance(node, ast.ImportFrom)
            or node.module != "django.views.decorators.csrf"
        ):
            continue
        for alias in node.names:
            if alias.name == "csrf_exempt":
                aliases.add(alias.asname or alias.name)
    return aliases


def _decorator_contains_name(
    node: ast.AST,
    expected: str,
    aliases: set[str],
) -> bool:
    return contains_name(node, expected, aliases)


def _has_unsafe_allow_any_class(
    node: ast.ClassDef,
    allow_any_names: set[str],
) -> bool:
    if not _class_uses_allow_any(node, allow_any_names):
        return False
    return _has_mutating_method(node) or _has_mutating_viewset_base(node)


def _class_uses_allow_any(
    node: ast.ClassDef,
    allow_any_names: set[str],
) -> bool:
    for statement in node.body:
        value: ast.AST | None = None
        if isinstance(statement, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "permission_classes"
            for target in statement.targets
        ):
            value = statement.value
        elif (
            isinstance(statement, ast.AnnAssign)
            and isinstance(statement.target, ast.Name)
            and statement.target.id == "permission_classes"
        ):
            value = statement.value
        if value is not None and contains_name(
            value,
            "AllowAny",
            allow_any_names,
        ):
            return True

        if (
            isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef))
            and statement.name == "get_permissions"
        ):
            for child in ast.walk(statement):
                if isinstance(child, ast.Return) and contains_name(
                    child.value,
                    "AllowAny",
                    allow_any_names,
                ):
                    return True
    return False


def _has_mutating_method(node: ast.ClassDef) -> bool:
    for statement in node.body:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
            statement.name in MUTATING_METHODS
            or statement.name in MUTATING_VIEWSET_ACTIONS
        ):
            return True
    return False


def _has_mutating_viewset_base(node: ast.ClassDef) -> bool:
    return any(
        last_name(base) in MUTATING_VIEWSET_BASES for base in node.bases
    )


def _allow_any_line(
    node: ast.ClassDef,
    allow_any_names: set[str],
) -> int | None:
    for statement in node.body:
        if isinstance(statement, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "permission_classes"
            for target in statement.targets
        ) and contains_name(statement.value, "AllowAny", allow_any_names):
            return statement.lineno
        if (
            isinstance(statement, ast.AnnAssign)
            and isinstance(statement.target, ast.Name)
            and statement.target.id == "permission_classes"
            and contains_name(statement.value, "AllowAny", allow_any_names)
        ):
            return statement.lineno
        if (
            isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef))
            and statement.name == "get_permissions"
        ):
            for child in ast.walk(statement):
                if isinstance(child, ast.Return) and contains_name(
                    child.value,
                    "AllowAny",
                    allow_any_names,
                ):
                    return child.lineno
    return node.lineno


def _has_unsafe_allow_any_function(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    allow_any_names: set[str],
) -> bool:
    return (
        _function_uses_allow_any(node, allow_any_names)
        and _function_accepts_mutating_methods(node)
    )


def _function_uses_allow_any(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    allow_any_names: set[str],
) -> bool:
    return any(
        isinstance(decorator, ast.Call)
        and last_name(decorator.func) == "permission_classes"
        and contains_name(decorator, "AllowAny", allow_any_names)
        for decorator in node.decorator_list
    )


def _function_accepts_mutating_methods(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> bool:
    for decorator in node.decorator_list:
        if (
            not isinstance(decorator, ast.Call)
            or last_name(decorator.func) != "api_view"
        ):
            continue
        for arg in decorator.args:
            for method in _literal_strings(arg):
                if method.upper() in MUTATING_HTTP_METHODS:
                    return True
    return False


def _allow_any_decorator_line(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    allow_any_names: set[str],
) -> int | None:
    for decorator in node.decorator_list:
        if (
            isinstance(decorator, ast.Call)
            and last_name(decorator.func) == "permission_classes"
            and contains_name(decorator, "AllowAny", allow_any_names)
        ):
            return decorator.lineno
    return node.lineno


def _literal_strings(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        values: list[str] = []
        for item in node.elts:
            values.extend(_literal_strings(item))
        return values
    return []
