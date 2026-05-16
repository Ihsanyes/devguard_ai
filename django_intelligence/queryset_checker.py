from __future__ import annotations

import ast
import re
from pathlib import Path

from django_intelligence.ast_helpers import (
    dotted_name,
    iter_body_nodes,
    name_parts,
)
from core.file_utils import is_test_file
from core.issues import Issue, Severity

RAW_SQL_RE = re.compile(
    r"\b(?:connection\.cursor\(\)\.execute|cursor\.execute|\.raw)\s*\("
)
SQL_INTERPOLATION_RE = re.compile(
    r"(?:cursor\.execute|\.raw)\s*\([^)]*(?:%|\.format\(|f['\"])",
    re.DOTALL,
)
LOOP_RE = re.compile(r"^(?P<indent>\s*)for\s+\w+\s+in\s+.+:", re.MULTILINE)
QUERY_IN_LOOP_RE = re.compile(r"\.objects\.(?:get|filter|all)\s*\(")

QUERY_METHODS = {"all", "count", "exists", "filter", "first", "get", "last"}
RELATED_QUERY_METHODS = {"all", "exists", "filter", "get"}
RAW_QUERY_METHODS = {"execute", "executemany"}
RAW_SQL_REASON = (
    "Raw SQL is harder to validate and can become injectable if user input "
    "reaches the query."
)
RAW_SQL_RECOMMENDATION = (
    "Prefer Django ORM filters. If raw SQL is unavoidable, use parameterized "
    "queries."
)
N_PLUS_ONE_REASON = (
    "A query executed per loop iteration can cause N+1 database performance "
    "problems."
)
N_PLUS_ONE_RECOMMENDATION = (
    "Use select_related(), prefetch_related(), annotate(), or bulk-load the "
    "related data before the loop."
)


class DjangoQuerysetChecker:
    source = "django.queryset"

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
        cursor_names = _cursor_names(tree)
        unsafe_sql_names = _unsafe_sql_names(tree)
        issues: list[Issue] = []
        for node in ast.walk(tree):
            if (
                not isinstance(node, ast.Call)
                or not _is_raw_sql_call(node, cursor_names)
            ):
                continue
            interpolated = bool(
                node.args
                and _is_interpolated_sql(node.args[0], unsafe_sql_names)
            )
            issues.append(
                Issue(
                    severity=(
                        Severity.HIGH if interpolated else Severity.MEDIUM
                    ),
                    issue_type="Possible SQL injection",
                    message="Raw SQL execution detected",
                    file_path=str(path),
                    line=getattr(node, "lineno", None),
                    reason=RAW_SQL_REASON,
                    recommendation=RAW_SQL_RECOMMENDATION,
                    source=self.source,
                )
            )

        issues.extend(self._detect_query_in_loop_ast(path, tree))
        return issues

    def _analyze_regex(self, path: Path, code: str) -> list[Issue]:
        issues: list[Issue] = []
        for line_number, line in enumerate(code.splitlines(), start=1):
            if RAW_SQL_RE.search(line):
                start = max(0, code.find(line) - 200)
                stop = code.find(line) + 500
                interpolated = bool(
                    SQL_INTERPOLATION_RE.search(code[start:stop])
                )
                issues.append(
                    Issue(
                        severity=(
                            Severity.HIGH
                            if interpolated
                            else Severity.MEDIUM
                        ),
                        issue_type="Possible SQL injection",
                        message="Raw SQL execution detected",
                        file_path=str(path),
                        line=line_number,
                        reason=RAW_SQL_REASON,
                        recommendation=RAW_SQL_RECOMMENDATION,
                        source=self.source,
                    )
                )

        issues.extend(self._detect_query_in_loop(path, code))
        return issues

    def _detect_query_in_loop_ast(
        self,
        path: Path,
        tree: ast.AST,
    ) -> list[Issue]:
        issues: list[Issue] = []
        seen_lines: set[int] = set()
        for node in ast.walk(tree):
            if not isinstance(node, (ast.For, ast.AsyncFor)):
                continue
            loop_targets = _target_names(node.target)
            for child in iter_body_nodes(node.body):
                if (
                    not isinstance(child, ast.Call)
                    or not _is_orm_query_call(child, loop_targets)
                ):
                    continue
                line_number = getattr(child, "lineno", None)
                if line_number in seen_lines:
                    break
                if line_number is not None:
                    seen_lines.add(line_number)
                issues.append(
                    Issue(
                        severity=Severity.MEDIUM,
                        issue_type="Potential N+1 query",
                        message="Database query inside a loop",
                        file_path=str(path),
                        line=line_number,
                        reason=N_PLUS_ONE_REASON,
                        recommendation=N_PLUS_ONE_RECOMMENDATION,
                        source=self.source,
                    )
                )
                break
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
                            reason=N_PLUS_ONE_REASON,
                            recommendation=N_PLUS_ONE_RECOMMENDATION,
                            source=self.source,
                        )
                    )
                    break
        return issues


def _cursor_names(tree: ast.AST) -> set[str]:
    names = {"cursor"}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and _is_connection_cursor_call(node.value)
        ):
            for target in node.targets:
                names.update(_target_names(target))
        elif (
            isinstance(node, ast.AnnAssign)
            and _is_connection_cursor_call(node.value)
        ):
            names.update(_target_names(node.target))
        elif (
            isinstance(node, ast.NamedExpr)
            and _is_connection_cursor_call(node.value)
        ):
            names.update(_target_names(node.target))
        elif isinstance(node, ast.With):
            for item in node.items:
                if (
                    item.optional_vars is not None
                    and _is_connection_cursor_call(item.context_expr)
                ):
                    names.update(_target_names(item.optional_vars))
    return names


def _unsafe_sql_names(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and _is_interpolated_sql(node.value, names)
        ):
            for target in node.targets:
                names.update(_target_names(target))
        elif (
            isinstance(node, ast.AnnAssign)
            and _is_interpolated_sql(node.value, names)
        ):
            names.update(_target_names(node.target))
        elif (
            isinstance(node, ast.NamedExpr)
            and _is_interpolated_sql(node.value, names)
        ):
            names.update(_target_names(node.target))
    return names


def _is_connection_cursor_call(node: ast.AST | None) -> bool:
    if not isinstance(node, ast.Call):
        return False
    parts = name_parts(node.func)
    return (
        len(parts) >= 2
        and parts[-1] == "cursor"
        and parts[-2] == "connection"
    )


def _is_raw_sql_call(node: ast.Call, cursor_names: set[str]) -> bool:
    if not isinstance(node.func, ast.Attribute):
        return False

    method_name = node.func.attr
    receiver_name = dotted_name(node.func.value)
    receiver_parts = name_parts(node.func.value)
    if method_name in RAW_QUERY_METHODS:
        return (
            receiver_name in cursor_names
            or "cursor" in receiver_parts
            or _is_connection_cursor_call(node.func.value)
        )

    if method_name != "raw":
        return False
    return (
        "objects" in receiver_parts
        or (
            receiver_parts
            and receiver_parts[-1] in {"get_queryset", "queryset"}
        )
    )


def _is_interpolated_sql(node: ast.AST | None, unsafe_names: set[str]) -> bool:
    if node is None:
        return False
    if isinstance(node, ast.JoinedStr):
        return True
    if isinstance(node, ast.Name):
        return node.id in unsafe_names
    if isinstance(node, ast.Call):
        return (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "format"
            and _looks_like_string_expression(node.func.value)
        )
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        return (
            _looks_like_string_expression(node.left)
            or _looks_like_string_expression(node.right)
        )
    return False


def _looks_like_string_expression(node: ast.AST | None) -> bool:
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str)
    if isinstance(node, (ast.JoinedStr, ast.FormattedValue)):
        return True
    if isinstance(node, ast.BinOp):
        return (
            _looks_like_string_expression(node.left)
            or _looks_like_string_expression(node.right)
        )
    if isinstance(node, ast.Call):
        return (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "format"
        )
    return isinstance(node, ast.Name)


def _is_orm_query_call(node: ast.Call, loop_targets: set[str]) -> bool:
    if (
        not isinstance(node.func, ast.Attribute)
        or node.func.attr not in QUERY_METHODS
    ):
        return False
    receiver_parts = name_parts(node.func.value)
    if "objects" in receiver_parts:
        return True
    if (
        node.func.attr in RELATED_QUERY_METHODS
        and loop_targets
        and receiver_parts
        and receiver_parts[0] in loop_targets
    ):
        return True
    return False


def _target_names(node: ast.AST | None) -> set[str]:
    if isinstance(node, ast.Name):
        return {node.id}
    if isinstance(node, (ast.Tuple, ast.List)):
        names: set[str] = set()
        for item in node.elts:
            names.update(_target_names(item))
        return names
    return set()
