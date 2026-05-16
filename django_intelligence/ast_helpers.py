from __future__ import annotations

import ast
from collections.abc import Iterable


def dotted_name(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = dotted_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    if isinstance(node, ast.Call):
        return dotted_name(node.func)
    if isinstance(node, ast.Subscript):
        return dotted_name(node.value)
    return None


def name_parts(node: ast.AST | None) -> list[str]:
    name = dotted_name(node)
    return name.split(".") if name else []


def last_name(node: ast.AST | None) -> str | None:
    parts = name_parts(node)
    return parts[-1] if parts else None


def contains_name(
    node: ast.AST | None,
    expected: str,
    aliases: set[str] | None = None,
) -> bool:
    aliases = aliases or set()
    names = {expected, *aliases}
    if isinstance(node, ast.Name):
        return node.id in names
    if isinstance(node, ast.Attribute):
        return (
            node.attr in names
            or contains_name(node.value, expected, aliases)
        )
    if isinstance(node, ast.Call):
        return contains_name(node.func, expected, aliases) or any(
            contains_name(arg, expected, aliases) for arg in node.args
        ) or any(
            contains_name(keyword.value, expected, aliases)
            for keyword in node.keywords
        )
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return any(
            contains_name(item, expected, aliases) for item in node.elts
        )
    if isinstance(node, ast.Dict):
        return any(
            contains_name(item, expected, aliases)
            for item in [*node.keys, *node.values]
            if item is not None
        )
    return False


def class_base_names(node: ast.ClassDef) -> set[str]:
    return {name for name in (last_name(base) for base in node.bases) if name}


def iter_body_nodes(statements: Iterable[ast.stmt]) -> Iterable[ast.AST]:
    stack: list[ast.AST] = list(reversed(list(statements)))
    while stack:
        node = stack.pop()
        if isinstance(
            node,
            (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda),
        ):
            continue
        yield node
        stack.extend(reversed(list(ast.iter_child_nodes(node))))
