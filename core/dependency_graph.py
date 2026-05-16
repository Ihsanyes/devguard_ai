from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from core.file_utils import (
    DEFAULT_IGNORED_DIRS,
    DEFAULT_SOURCE_EXTENSIONS,
    discover_source_files,
    read_text_limited,
    relative_to_root,
    should_analyze_path,
)

DEPENDENCY_GRAPH_VERSION = "devguard.dependency_graph.v1"

PYTHON_EXTENSIONS = {".py"}
REACT_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx"}
SERVICE_PATH_PARTS = {"service", "services", "api", "apis", "client", "clients"}
REACT_VIEW_PATH_PARTS = {"page", "pages", "route", "routes", "screen", "screens", "view", "views"}

JS_IMPORT_FROM_RE = re.compile(
    r"^\s*import\s+(?P<body>.+?)\s+from\s+['\"](?P<spec>[^'\"]+)['\"]",
    re.MULTILINE,
)
JS_SIDE_EFFECT_IMPORT_RE = re.compile(
    r"^\s*import\s+['\"](?P<spec>[^'\"]+)['\"]",
    re.MULTILINE,
)
JS_DYNAMIC_IMPORT_RE = re.compile(
    r"import\(\s*['\"](?P<spec>[^'\"]+)['\"]\s*\)",
    re.MULTILINE,
)
JS_REQUIRE_RE = re.compile(
    r"require\(\s*['\"](?P<spec>[^'\"]+)['\"]\s*\)",
    re.MULTILINE,
)
JS_FUNCTION_RE = re.compile(
    r"(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+"
    r"(?P<name>[A-Za-z_$][\w$]*)\s*\(",
    re.MULTILINE,
)
JS_CLASS_RE = re.compile(
    r"(?:export\s+)?(?:default\s+)?class\s+(?P<name>[A-Za-z_$][\w$]*)",
    re.MULTILINE,
)
JS_CONST_RE = re.compile(
    r"(?:export\s+)?const\s+(?P<name>[A-Za-z_$][\w$]*)\s*=\s*"
    r"(?:(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>|"
    r"(?:React\.)?(?:memo|forwardRef)\s*\()",
    re.MULTILINE,
)
JS_DEFAULT_EXPORT_RE = re.compile(
    r"export\s+default\s+(?P<name>[A-Za-z_$][\w$]*)",
    re.MULTILINE,
)
JS_ROUTE_RE = re.compile(r"<Route\b(?P<attrs>[^>]*)>", re.MULTILINE | re.DOTALL)
JS_ROUTE_PATH_RE = re.compile(r"\bpath\s*=\s*['\"](?P<route>[^'\"]+)['\"]")
JS_ROUTE_ELEMENT_RE = re.compile(
    r"\belement\s*=\s*{\s*<(?P<component>[A-Za-z_$][\w$]*)"
)
JS_ROUTE_COMPONENT_RE = re.compile(
    r"\bcomponent\s*=\s*{\s*(?P<component>[A-Za-z_$][\w$]*)\s*}"
)


@dataclass(slots=True)
class DependencyNode:
    id: str
    kind: str
    name: str
    path: str | None = None
    line: int | None = None
    framework: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "kind": self.kind,
            "name": self.name,
            "path": self.path,
            "line": self.line,
            "framework": self.framework,
        }
        if self.metadata:
            payload["metadata"] = dict(self.metadata)
        return payload


@dataclass(slots=True)
class DependencyEdge:
    source: str
    target: str
    relationship: str
    path: str | None = None
    line: int | None = None
    evidence: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "source": self.source,
            "target": self.target,
            "relationship": self.relationship,
            "path": self.path,
            "line": self.line,
            "evidence": self.evidence,
        }
        if self.metadata:
            payload["metadata"] = dict(self.metadata)
        return payload


class DependencyGraph:
    """Compact project dependency graph for analysis and future RAG indexing."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.nodes: dict[str, DependencyNode] = {}
        self.edges: list[DependencyEdge] = []
        self._edge_keys: set[tuple[str, str, str, str | None]] = set()

    def add_node(self, node: DependencyNode) -> str:
        current = self.nodes.get(node.id)
        if current is None:
            self.nodes[node.id] = node
            return node.id
        current.metadata.update(node.metadata)
        if current.path is None:
            current.path = node.path
        if current.line is None:
            current.line = node.line
        if current.framework is None:
            current.framework = node.framework
        return current.id

    def add_edge(
        self,
        source: str,
        target: str | None,
        relationship: str,
        *,
        path: str | None = None,
        line: int | None = None,
        evidence: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if target is None or source == target:
            return
        if source not in self.nodes or target not in self.nodes:
            return
        key = (source, target, relationship, path)
        if key in self._edge_keys:
            return
        self._edge_keys.add(key)
        self.edges.append(
            DependencyEdge(
                source=source,
                target=target,
                relationship=relationship,
                path=path,
                line=line,
                evidence=evidence,
                metadata=metadata or {},
            )
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": DEPENDENCY_GRAPH_VERSION,
            "root": str(self.root),
            "nodes": [self.nodes[node_id].to_dict() for node_id in sorted(self.nodes)],
            "edges": [edge.to_dict() for edge in self.edges],
        }

    def to_rag_documents(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        outbound: dict[str, list[DependencyEdge]] = {}
        inbound: dict[str, list[DependencyEdge]] = {}
        for edge in self.edges:
            outbound.setdefault(edge.source, []).append(edge)
            inbound.setdefault(edge.target, []).append(edge)

        for node_id in sorted(self.nodes):
            node = self.nodes[node_id]
            statements = [
                f"{node.kind} {node.name}",
                f"path={node.path}" if node.path else "path=<external>",
            ]
            if node.framework:
                statements.append(f"framework={node.framework}")
            for edge in outbound.get(node_id, []):
                target = self.nodes[edge.target]
                statements.append(
                    f"{edge.relationship} -> {target.kind} {target.name} ({target.path})"
                )
            for edge in inbound.get(node_id, []):
                source = self.nodes[edge.source]
                statements.append(
                    f"{source.kind} {source.name} ({source.path}) -> {edge.relationship}"
                )
            records.append(
                {
                    "id": node.id,
                    "document": "\n".join(statements),
                    "metadata": {
                        "graph_version": DEPENDENCY_GRAPH_VERSION,
                        "graph_record_type": "node",
                        "node_id": node.id,
                        "node_kind": node.kind,
                        "path": node.path or "",
                        "framework": node.framework or "",
                    },
                }
            )
        return records

    def related_nodes(self, node_id: str, depth: int = 1) -> list[DependencyNode]:
        if node_id not in self.nodes or depth < 1:
            return []
        seen = {node_id}
        frontier = {node_id}
        for _ in range(depth):
            next_frontier: set[str] = set()
            for edge in self.edges:
                if edge.source in frontier and edge.target not in seen:
                    next_frontier.add(edge.target)
                if edge.target in frontier and edge.source not in seen:
                    next_frontier.add(edge.source)
            seen.update(next_frontier)
            frontier = next_frontier
            if not frontier:
                break
        seen.remove(node_id)
        return [self.nodes[item] for item in sorted(seen)]


@dataclass(slots=True)
class _ImportBinding:
    alias: str
    target_id: str
    module: str | None
    line: int
    evidence: str


@dataclass(slots=True)
class _JsSymbolSpan:
    name: str
    node_id: str
    start: int
    end: int


class ProjectDependencyGraphBuilder:
    """Builds a cross-file graph without retaining source contents."""

    def __init__(
        self,
        project_root: Path,
        *,
        source_extensions: Iterable[str] | None = None,
        ignored_dirs: Iterable[str] | None = None,
        max_file_bytes: int = 80_000,
    ) -> None:
        self.project_root = project_root.resolve()
        self.source_extensions = tuple(source_extensions or DEFAULT_SOURCE_EXTENSIONS)
        self.ignored_dirs = tuple(ignored_dirs or DEFAULT_IGNORED_DIRS)
        self.max_file_bytes = max_file_bytes
        self.graph = DependencyGraph(self.project_root)
        self._file_node_by_path: dict[Path, str] = {}
        self._python_modules: dict[str, str] = {}
        self._js_modules: dict[str, str] = {}
        self._symbols: dict[str, str] = {}
        self._symbols_by_file: dict[str, dict[str, str]] = {}
        self._simple_symbols: dict[str, set[str]] = {}
        self._default_export_by_file: dict[str, str] = {}

    def build(self, paths: Iterable[Path] | None = None) -> DependencyGraph:
        self._reset()
        source_paths = self._source_paths(paths)
        self._index_files(source_paths)
        for path in source_paths:
            self._collect_symbols(path)
        for path in source_paths:
            self._collect_edges(path)
        return self.graph

    def _reset(self) -> None:
        self.graph = DependencyGraph(self.project_root)
        self._file_node_by_path = {}
        self._python_modules = {}
        self._js_modules = {}
        self._symbols = {}
        self._symbols_by_file = {}
        self._simple_symbols = {}
        self._default_export_by_file = {}

    def _source_paths(self, paths: Iterable[Path] | None) -> list[Path]:
        if paths is None:
            return discover_source_files(
                self.project_root,
                self.source_extensions,
                self.ignored_dirs,
            )
        result: list[Path] = []
        for raw_path in paths:
            path = raw_path if raw_path.is_absolute() else self.project_root / raw_path
            path = path.resolve()
            if path.is_file() and should_analyze_path(
                path,
                self.project_root,
                self.source_extensions,
                self.ignored_dirs,
            ):
                result.append(path)
        return sorted(result)

    def _index_files(self, paths: list[Path]) -> None:
        for path in paths:
            relative = self._relative(path)
            node_id = f"file:{relative}"
            self._file_node_by_path[path] = node_id
            self.graph.add_node(
                DependencyNode(
                    id=node_id,
                    kind=self._file_kind(path),
                    name=Path(relative).name,
                    path=relative,
                    framework=self._framework_for_file(path),
                    metadata={"module": self._module_name(path)},
                )
            )
            if path.suffix.lower() in PYTHON_EXTENSIONS:
                self._python_modules[self._python_module_name(path)] = node_id
            elif path.suffix.lower() in REACT_EXTENSIONS:
                for key in self._js_module_keys(path):
                    self._js_modules[key] = node_id

    def _collect_symbols(self, path: Path) -> None:
        suffix = path.suffix.lower()
        if suffix in PYTHON_EXTENSIONS:
            self._collect_python_symbols(path)
        elif suffix in REACT_EXTENSIONS:
            self._collect_js_symbols(path)

    def _collect_edges(self, path: Path) -> None:
        suffix = path.suffix.lower()
        if suffix in PYTHON_EXTENSIONS:
            self._collect_python_edges(path)
        elif suffix in REACT_EXTENSIONS:
            self._collect_js_edges(path)

    def _collect_python_symbols(self, path: Path) -> None:
        tree = self._python_tree(path)
        if tree is None:
            return
        module = self._python_module_name(path)
        file_node = self._file_node_by_path[path]
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                bases = [self._python_expr_name(base) for base in node.bases]
                kind = self._python_class_kind(path, bases)
                self._add_symbol(
                    path,
                    module,
                    node.name,
                    kind,
                    node.lineno,
                    framework=self._framework_for_symbol(kind),
                    metadata={"bases": [base for base in bases if base]},
                )
                self.graph.add_edge(
                    file_node,
                    self._symbols[f"{module}.{node.name}"],
                    "declares",
                    path=self._relative(path),
                    line=node.lineno,
                    evidence=node.name,
                )
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = self._python_function_kind(path, node)
                self._add_symbol(
                    path,
                    module,
                    node.name,
                    kind,
                    node.lineno,
                    framework=self._framework_for_symbol(kind),
                    metadata={"async": isinstance(node, ast.AsyncFunctionDef)},
                )
                self.graph.add_edge(
                    file_node,
                    self._symbols[f"{module}.{node.name}"],
                    "declares",
                    path=self._relative(path),
                    line=node.lineno,
                    evidence=node.name,
                )

    def _collect_js_symbols(self, path: Path) -> None:
        text = self._read(path)
        file_node = self._file_node_by_path[path]
        module = self._js_primary_key(path)
        discovered: dict[str, tuple[str, int, int]] = {}

        for regex in (JS_FUNCTION_RE, JS_CLASS_RE, JS_CONST_RE):
            for match in regex.finditer(text):
                name = match.group("name")
                if not name or name in discovered:
                    continue
                discovered[name] = (
                    self._js_symbol_kind(path, name),
                    self._line_for_offset(text, match.start()),
                    match.start(),
                )

        for name, (kind, line, _start) in discovered.items():
            node_id = self._add_symbol(
                path,
                module,
                name,
                kind,
                line,
                framework=self._framework_for_js_symbol(kind),
            )
            self.graph.add_edge(
                file_node,
                node_id,
                "declares",
                path=self._relative(path),
                line=line,
                evidence=name,
            )

        for match in JS_DEFAULT_EXPORT_RE.finditer(text):
            name = match.group("name")
            if name in self._symbols_by_file.get(file_node, {}):
                self._default_export_by_file[file_node] = self._symbols_by_file[file_node][name]
                return

        file_symbols = self._symbols_by_file.get(file_node, {})
        stem = path.stem
        if stem in file_symbols:
            self._default_export_by_file[file_node] = file_symbols[stem]
        elif len(file_symbols) == 1:
            self._default_export_by_file[file_node] = next(iter(file_symbols.values()))

    def _collect_python_edges(self, path: Path) -> None:
        tree = self._python_tree(path)
        if tree is None:
            return
        file_node = self._file_node_by_path[path]
        module = self._python_module_name(path)
        imports = self._python_imports(tree, module)
        for binding in imports.values():
            self.graph.add_edge(
                file_node,
                binding.target_id,
                "imports",
                path=self._relative(path),
                line=binding.line,
                evidence=binding.evidence,
            )

        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                source_id = self._symbols.get(f"{module}.{node.name}")
                if source_id is None:
                    continue
                source_kind = self.graph.nodes[source_id].kind
                if source_kind == "serializer":
                    self._add_serializer_edges(path, node, source_id, imports)
                if source_kind == "view":
                    self._add_view_config_edges(path, node, source_id, imports)
                self._add_python_reference_edges(path, node, source_id, imports)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                source_id = self._symbols.get(f"{module}.{node.name}")
                if source_id is not None:
                    self._add_python_reference_edges(path, node, source_id, imports)

        if path.stem == "urls":
            self._add_django_url_edges(path, tree, imports)

    def _collect_js_edges(self, path: Path) -> None:
        text = self._read(path)
        file_node = self._file_node_by_path[path]
        imports = self._js_imports(path, text)
        for binding in imports.values():
            self.graph.add_edge(
                file_node,
                binding.target_id,
                "imports",
                path=self._relative(path),
                line=binding.line,
                evidence=binding.evidence,
            )

        spans = self._js_symbol_spans(path, text)
        for span in spans:
            source_text = text[span.start : span.end]
            for alias, binding in imports.items():
                if re.search(rf"\b{re.escape(alias)}\b", source_text):
                    self.graph.add_edge(
                        span.node_id,
                        binding.target_id,
                        self._reference_relationship(span.node_id, binding.target_id),
                        path=self._relative(path),
                        line=binding.line,
                        evidence=alias,
                    )

        self._add_react_route_edges(path, text, imports)

    def _add_serializer_edges(
        self,
        path: Path,
        class_node: ast.ClassDef,
        source_id: str,
        imports: dict[str, _ImportBinding],
    ) -> None:
        for item in class_node.body:
            if not isinstance(item, ast.ClassDef) or item.name != "Meta":
                continue
            for statement in item.body:
                if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
                    continue
                targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
                if not any(self._target_name(target) == "model" for target in targets):
                    continue
                target_id = self._resolve_python_expr(path, statement.value, imports)
                self.graph.add_edge(
                    source_id,
                    target_id,
                    "serializes",
                    path=self._relative(path),
                    line=getattr(statement, "lineno", class_node.lineno),
                    evidence=self._python_expr_name(statement.value) or "Meta.model",
                )

    def _add_view_config_edges(
        self,
        path: Path,
        class_node: ast.ClassDef,
        source_id: str,
        imports: dict[str, _ImportBinding],
    ) -> None:
        for statement in class_node.body:
            if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
                continue
            targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
            target_names = {self._target_name(target) for target in targets}
            if "serializer_class" in target_names:
                target_id = self._resolve_python_expr(path, statement.value, imports)
                self.graph.add_edge(
                    source_id,
                    target_id,
                    "uses_serializer",
                    path=self._relative(path),
                    line=getattr(statement, "lineno", class_node.lineno),
                    evidence=self._python_expr_name(statement.value) or "serializer_class",
                )
            if "queryset" in target_names or "model" in target_names:
                model_id = self._model_from_queryset_expr(path, statement.value, imports)
                relationship = "queries_model" if "queryset" in target_names else "uses_model"
                self.graph.add_edge(
                    source_id,
                    model_id,
                    relationship,
                    path=self._relative(path),
                    line=getattr(statement, "lineno", class_node.lineno),
                    evidence=self._python_expr_name(statement.value) or relationship,
                )

    def _add_python_reference_edges(
        self,
        path: Path,
        node: ast.AST,
        source_id: str,
        imports: dict[str, _ImportBinding],
    ) -> None:
        visitor = _PythonReferenceVisitor(node)
        visitor.visit(node)
        for name, line in visitor.names:
            target_id = self._resolve_python_name(path, name, imports)
            self.graph.add_edge(
                source_id,
                target_id,
                self._reference_relationship(source_id, target_id),
                path=self._relative(path),
                line=line,
                evidence=name,
            )
        for base, attribute, line in visitor.attributes:
            target_id = self._resolve_python_attribute(path, base, attribute, imports)
            self.graph.add_edge(
                source_id,
                target_id,
                self._reference_relationship(source_id, target_id),
                path=self._relative(path),
                line=line,
                evidence=f"{base}.{attribute}",
            )

    def _add_django_url_edges(
        self,
        path: Path,
        tree: ast.AST,
        imports: dict[str, _ImportBinding],
    ) -> None:
        file_node = self._file_node_by_path[path]
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            call_name = self._python_expr_name(node.func)
            if call_name not in {"path", "re_path", "url"}:
                continue
            if not node.args or not isinstance(node.args[0], ast.Constant):
                continue
            route = str(node.args[0].value)
            route_id = f"url:{self._relative(path)}:{node.lineno}:{route}"
            self.graph.add_node(
                DependencyNode(
                    id=route_id,
                    kind="url",
                    name=route,
                    path=self._relative(path),
                    line=node.lineno,
                    framework="django",
                    metadata={"router": call_name},
                )
            )
            self.graph.add_edge(
                file_node,
                route_id,
                "declares",
                path=self._relative(path),
                line=node.lineno,
                evidence=route,
            )
            if len(node.args) < 2:
                continue
            target_id, relationship = self._resolve_django_url_target(path, node.args[1], imports)
            self.graph.add_edge(
                route_id,
                target_id,
                relationship,
                path=self._relative(path),
                line=node.lineno,
                evidence=self._python_expr_name(node.args[1]) or route,
            )

    def _add_react_route_edges(
        self,
        path: Path,
        text: str,
        imports: dict[str, _ImportBinding],
    ) -> None:
        file_node = self._file_node_by_path[path]
        for match in JS_ROUTE_RE.finditer(text):
            attrs = match.group("attrs")
            route_match = JS_ROUTE_PATH_RE.search(attrs)
            if route_match is None:
                continue
            route = route_match.group("route")
            line = self._line_for_offset(text, match.start())
            route_id = f"url:{self._relative(path)}:{line}:{route}"
            self.graph.add_node(
                DependencyNode(
                    id=route_id,
                    kind="url",
                    name=route,
                    path=self._relative(path),
                    line=line,
                    framework="react",
                    metadata={"router": "react-router"},
                )
            )
            self.graph.add_edge(
                file_node,
                route_id,
                "declares",
                path=self._relative(path),
                line=line,
                evidence=route,
            )
            component_match = JS_ROUTE_ELEMENT_RE.search(attrs) or JS_ROUTE_COMPONENT_RE.search(attrs)
            if component_match is None:
                continue
            component = component_match.group("component")
            target_id = self._resolve_js_alias(path, component, imports)
            self.graph.add_edge(
                route_id,
                target_id,
                "routes_to",
                path=self._relative(path),
                line=line,
                evidence=component,
            )

    def _python_imports(self, tree: ast.AST, current_module: str) -> dict[str, _ImportBinding]:
        imports: dict[str, _ImportBinding] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    bind_name = alias.asname or alias.name.split(".")[0]
                    target_module = alias.name
                    target_id = self._resolve_python_module_id(target_module)
                    imports[bind_name] = _ImportBinding(
                        alias=bind_name,
                        target_id=target_id,
                        module=target_module,
                        line=node.lineno,
                        evidence=alias.name,
                    )
            elif isinstance(node, ast.ImportFrom):
                module = self._absolute_import_module(current_module, node.module, node.level)
                if node.names and node.names[0].name == "*":
                    target_id = self._resolve_python_module_id(module or "")
                    imports[module or "*"] = _ImportBinding(
                        alias=module or "*",
                        target_id=target_id,
                        module=module,
                        line=node.lineno,
                        evidence=f"from {module} import *",
                    )
                    continue
                for alias in node.names:
                    bind_name = alias.asname or alias.name
                    target_module = f"{module}.{alias.name}" if module else alias.name
                    target_id = self._resolve_python_import_target(module, alias.name)
                    imports[bind_name] = _ImportBinding(
                        alias=bind_name,
                        target_id=target_id,
                        module=module if target_id != self._resolve_python_module_id(target_module) else target_module,
                        line=node.lineno,
                        evidence=f"from {module or ''} import {alias.name}",
                    )
        return imports

    def _js_imports(self, path: Path, text: str) -> dict[str, _ImportBinding]:
        imports: dict[str, _ImportBinding] = {}
        for match in JS_IMPORT_FROM_RE.finditer(text):
            spec = match.group("spec")
            line = self._line_for_offset(text, match.start())
            target_file_id = self._resolve_js_spec(path, spec)
            body = match.group("body").strip()
            for alias, imported in self._parse_js_import_body(body):
                target_id = self._resolve_js_import_target(target_file_id, imported)
                imports[alias] = _ImportBinding(
                    alias=alias,
                    target_id=target_id,
                    module=self.graph.nodes[target_file_id].path if target_file_id else spec,
                    line=line,
                    evidence=spec,
                )
        for regex in (JS_SIDE_EFFECT_IMPORT_RE, JS_DYNAMIC_IMPORT_RE, JS_REQUIRE_RE):
            for match in regex.finditer(text):
                spec = match.group("spec")
                line = self._line_for_offset(text, match.start())
                target_id = self._resolve_js_spec(path, spec) or self._external_node(spec, "javascript")
                imports.setdefault(
                    spec,
                    _ImportBinding(
                        alias=spec,
                        target_id=target_id,
                        module=spec,
                        line=line,
                        evidence=spec,
                    ),
                )
        return imports

    def _parse_js_import_body(self, body: str) -> list[tuple[str, str | None]]:
        if body.startswith("type "):
            body = body[5:].strip()
        result: list[tuple[str, str | None]] = []
        named_match = re.search(r"{(?P<named>[^}]+)}", body)
        namespace_match = re.search(r"\*\s+as\s+(?P<name>[A-Za-z_$][\w$]*)", body)
        leading = body
        if named_match:
            leading = body[: named_match.start()].strip().rstrip(",")
            for item in named_match.group("named").split(","):
                item = item.strip()
                if not item:
                    continue
                if item.startswith("type "):
                    item = item[5:].strip()
                parts = [part.strip() for part in re.split(r"\s+as\s+", item)]
                imported = parts[0]
                alias = parts[-1]
                result.append((alias, imported))
        if namespace_match:
            result.append((namespace_match.group("name"), None))
            leading = ""
        if leading and re.match(r"^[A-Za-z_$][\w$]*$", leading):
            result.append((leading, "default"))
        return result

    def _resolve_python_import_target(self, module: str | None, name: str) -> str:
        if module:
            symbol_key = f"{module}.{name}"
            if symbol_key in self._symbols:
                return self._symbols[symbol_key]
            child_module = f"{module}.{name}"
            if child_module in self._python_modules:
                return self._python_modules[child_module]
            if module in self._python_modules:
                return self._python_modules[module]
            return self._external_node(symbol_key, "python")
        if name in self._python_modules:
            return self._python_modules[name]
        return self._external_node(name, "python")

    def _resolve_python_module_id(self, module: str) -> str:
        if module in self._python_modules:
            return self._python_modules[module]
        best_match = ""
        for candidate in self._python_modules:
            if module == candidate or module.startswith(f"{candidate}."):
                if len(candidate) > len(best_match):
                    best_match = candidate
        if best_match:
            symbol_key = module
            if symbol_key in self._symbols:
                return self._symbols[symbol_key]
            return self._python_modules[best_match]
        return self._external_node(module, "python")

    def _resolve_python_expr(
        self,
        path: Path,
        expression: ast.AST,
        imports: dict[str, _ImportBinding],
    ) -> str | None:
        if isinstance(expression, ast.Name):
            return self._resolve_python_name(path, expression.id, imports)
        if isinstance(expression, ast.Attribute):
            base = self._leftmost_name(expression)
            if base:
                return self._resolve_python_attribute(path, base, expression.attr, imports)
        if isinstance(expression, ast.Call):
            return self._resolve_python_expr(path, expression.func, imports)
        return None

    def _resolve_python_name(
        self,
        path: Path,
        name: str,
        imports: dict[str, _ImportBinding],
    ) -> str | None:
        if name in imports:
            return imports[name].target_id
        module = self._python_module_name(path)
        local_key = f"{module}.{name}"
        if local_key in self._symbols:
            return self._symbols[local_key]
        simple = self._simple_symbols.get(name, set())
        if len(simple) == 1:
            return next(iter(simple))
        return None

    def _resolve_python_attribute(
        self,
        path: Path,
        base: str,
        attribute: str,
        imports: dict[str, _ImportBinding],
    ) -> str | None:
        binding = imports.get(base)
        if binding and binding.module:
            symbol_key = f"{binding.module}.{attribute}"
            if symbol_key in self._symbols:
                return self._symbols[symbol_key]
            module_key = f"{binding.module}.{attribute}"
            if module_key in self._python_modules:
                return self._python_modules[module_key]
            return binding.target_id
        return self._resolve_python_name(path, attribute, imports)

    def _resolve_django_url_target(
        self,
        path: Path,
        expression: ast.AST,
        imports: dict[str, _ImportBinding],
    ) -> tuple[str | None, str]:
        if isinstance(expression, ast.Call):
            call_name = self._python_expr_name(expression.func)
            if call_name == "include" and expression.args:
                first = expression.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    return self._resolve_python_module_id(first.value), "includes"
            if isinstance(expression.func, ast.Attribute) and expression.func.attr == "as_view":
                return self._resolve_python_expr(path, expression.func.value, imports), "routes_to"
            return self._resolve_python_expr(path, expression.func, imports), "routes_to"
        return self._resolve_python_expr(path, expression, imports), "routes_to"

    def _model_from_queryset_expr(
        self,
        path: Path,
        expression: ast.AST,
        imports: dict[str, _ImportBinding],
    ) -> str | None:
        if isinstance(expression, ast.Name):
            return self._resolve_python_name(path, expression.id, imports)
        if isinstance(expression, ast.Attribute):
            if expression.attr == "objects":
                return self._resolve_python_expr(path, expression.value, imports)
            return self._model_from_queryset_expr(path, expression.value, imports)
        if isinstance(expression, ast.Call):
            return self._model_from_queryset_expr(path, expression.func, imports)
        return None

    def _resolve_js_import_target(self, target_file_id: str | None, imported: str | None) -> str:
        if target_file_id is None:
            return self._external_node(imported or "module", "javascript")
        if imported == "default":
            return self._default_export_by_file.get(target_file_id, target_file_id)
        if imported and imported in self._symbols_by_file.get(target_file_id, {}):
            return self._symbols_by_file[target_file_id][imported]
        return target_file_id

    def _resolve_js_alias(
        self,
        path: Path,
        name: str,
        imports: dict[str, _ImportBinding],
    ) -> str | None:
        if name in imports:
            return imports[name].target_id
        file_node = self._file_node_by_path[path]
        if name in self._symbols_by_file.get(file_node, {}):
            return self._symbols_by_file[file_node][name]
        simple = self._simple_symbols.get(name, set())
        if len(simple) == 1:
            return next(iter(simple))
        return None

    def _resolve_js_spec(self, path: Path, spec: str) -> str | None:
        if spec.startswith("."):
            base = (path.parent / spec).resolve()
        else:
            base = (self.project_root / spec).resolve()
        candidates = [
            base,
            Path(f"{base}.ts"),
            Path(f"{base}.tsx"),
            Path(f"{base}.js"),
            Path(f"{base}.jsx"),
            base / "index.ts",
            base / "index.tsx",
            base / "index.js",
            base / "index.jsx",
        ]
        for candidate in candidates:
            if candidate in self._file_node_by_path:
                return self._file_node_by_path[candidate]
        if not spec.startswith("."):
            return self._external_node(spec, "javascript")
        return None

    def _external_node(self, name: str, framework: str) -> str:
        node_id = f"external:{framework}:{name}"
        self.graph.add_node(
            DependencyNode(
                id=node_id,
                kind="external_module",
                name=name,
                framework=framework,
            )
        )
        return node_id

    def _add_symbol(
        self,
        path: Path,
        module: str,
        name: str,
        kind: str,
        line: int,
        *,
        framework: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        relative = self._relative(path)
        node_id = f"symbol:{relative}:{name}"
        self.graph.add_node(
            DependencyNode(
                id=node_id,
                kind=kind,
                name=name,
                path=relative,
                line=line,
                framework=framework,
                metadata=metadata or {},
            )
        )
        self._symbols[f"{module}.{name}"] = node_id
        file_node = self._file_node_by_path[path]
        self._symbols_by_file.setdefault(file_node, {})[name] = node_id
        self._simple_symbols.setdefault(name, set()).add(node_id)
        return node_id

    def _js_symbol_spans(self, path: Path, text: str) -> list[_JsSymbolSpan]:
        file_node = self._file_node_by_path[path]
        symbols = self._symbols_by_file.get(file_node, {})
        matches: list[tuple[int, str, str]] = []
        for regex in (JS_FUNCTION_RE, JS_CLASS_RE, JS_CONST_RE):
            for match in regex.finditer(text):
                name = match.group("name")
                if name in symbols:
                    matches.append((match.start(), name, symbols[name]))
        matches.sort()
        spans: list[_JsSymbolSpan] = []
        for index, (start, name, node_id) in enumerate(matches):
            end = matches[index + 1][0] if index + 1 < len(matches) else len(text)
            spans.append(_JsSymbolSpan(name=name, node_id=node_id, start=start, end=end))
        return spans

    def _python_class_kind(self, path: Path, bases: list[str | None]) -> str:
        clean_bases = {base or "" for base in bases}
        stem = path.stem.lower()
        if any(base.endswith("Model") or base == "Model" for base in clean_bases):
            return "model"
        if stem == "models":
            return "model"
        if any("Serializer" in base for base in clean_bases) or stem == "serializers":
            return "serializer"
        if any(
            base.endswith(
                (
                    "APIView",
                    "View",
                    "ViewSet",
                    "ModelViewSet",
                    "GenericViewSet",
                    "GenericAPIView",
                )
            )
            for base in clean_bases
        ) or stem == "views":
            return "view"
        if self._is_service_path(path):
            return "service"
        return "python_class"

    def _python_function_kind(
        self,
        path: Path,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
    ) -> str:
        if self._is_service_path(path):
            return "service"
        if path.stem == "views":
            arg_names = {arg.arg for arg in node.args.args}
            decorator_names = {self._python_expr_name(item) for item in node.decorator_list}
            if "request" in arg_names or "api_view" in decorator_names:
                return "view"
        return "python_function"

    def _js_symbol_kind(self, path: Path, name: str) -> str:
        if self._is_service_path(path):
            return "service"
        if re.match(r"^use[A-Z0-9]", name):
            return "react_hook"
        if self._is_react_view_path(path):
            return "view"
        if name[:1].isupper():
            return "react_component"
        return "javascript_function"

    def _reference_relationship(self, source_id: str, target_id: str | None) -> str:
        if target_id is None or target_id not in self.graph.nodes:
            return "references"
        source_kind = self.graph.nodes[source_id].kind
        target_kind = self.graph.nodes[target_id].kind
        if target_kind == "service":
            return "uses_service"
        if target_kind == "serializer":
            return "uses_serializer"
        if target_kind == "model":
            return "references_model" if source_kind != "view" else "queries_model"
        if target_kind == "view":
            return "references_view"
        if target_kind == "url":
            return "references_url"
        return "references"

    def _file_kind(self, path: Path) -> str:
        suffix = path.suffix.lower()
        stem = path.stem.lower()
        if suffix in PYTHON_EXTENSIONS:
            if stem == "models":
                return "model_file"
            if stem == "serializers":
                return "serializer_file"
            if stem == "views":
                return "view_file"
            if stem == "urls":
                return "url_file"
            if self._is_service_path(path):
                return "service_file"
            return "python_file"
        if suffix in REACT_EXTENSIONS:
            if self._is_service_path(path):
                return "service_file"
            if self._is_react_view_path(path):
                return "view_file"
            return "react_file"
        return "source_file"

    def _framework_for_file(self, path: Path) -> str | None:
        if path.suffix.lower() in PYTHON_EXTENSIONS:
            if path.stem in {"models", "serializers", "views", "urls"} or self._is_service_path(path):
                return "django"
            return "python"
        if path.suffix.lower() in REACT_EXTENSIONS:
            return "react"
        return None

    def _framework_for_symbol(self, kind: str) -> str | None:
        if kind in {"model", "serializer", "view", "service"}:
            return "django"
        if kind in {"react_component", "react_hook"}:
            return "react"
        return None

    def _framework_for_js_symbol(self, kind: str) -> str | None:
        if kind in {"view", "service", "react_component", "react_hook", "javascript_function"}:
            return "react"
        return None

    def _module_name(self, path: Path) -> str:
        if path.suffix.lower() in PYTHON_EXTENSIONS:
            return self._python_module_name(path)
        if path.suffix.lower() in REACT_EXTENSIONS:
            return self._js_primary_key(path)
        return self._relative(path)

    def _python_module_name(self, path: Path) -> str:
        relative = path.resolve().relative_to(self.project_root).with_suffix("")
        parts = list(relative.parts)
        if parts and parts[-1] == "__init__":
            parts.pop()
        return ".".join(parts)

    def _absolute_import_module(
        self,
        current_module: str,
        module: str | None,
        level: int,
    ) -> str | None:
        if level == 0:
            return module
        parts = current_module.split(".")
        base = parts[:-level]
        if module:
            base.extend(module.split("."))
        return ".".join(base) if base else module

    def _js_module_keys(self, path: Path) -> set[str]:
        relative = path.resolve().relative_to(self.project_root)
        no_suffix = relative.with_suffix("").as_posix()
        keys = {no_suffix, relative.as_posix()}
        if path.stem == "index":
            parent = relative.parent.as_posix()
            if parent != ".":
                keys.add(parent)
        return keys

    def _js_primary_key(self, path: Path) -> str:
        return sorted(self._js_module_keys(path))[0]

    def _is_service_path(self, path: Path) -> bool:
        parts = {part.lower() for part in path.parts}
        return bool(parts & SERVICE_PATH_PARTS) or path.stem.lower() in SERVICE_PATH_PARTS

    def _is_react_view_path(self, path: Path) -> bool:
        parts = {part.lower() for part in path.parts}
        return bool(parts & REACT_VIEW_PATH_PARTS)

    def _python_tree(self, path: Path) -> ast.AST | None:
        try:
            return ast.parse(self._read(path), filename=str(path))
        except SyntaxError:
            return None

    def _read(self, path: Path) -> str:
        return read_text_limited(path, self.max_file_bytes)

    def _relative(self, path: Path) -> str:
        return relative_to_root(path, self.project_root).replace("\\", "/")

    def _line_for_offset(self, text: str, offset: int) -> int:
        return text.count("\n", 0, offset) + 1

    def _python_expr_name(self, expression: ast.AST | None) -> str | None:
        if expression is None:
            return None
        if isinstance(expression, ast.Name):
            return expression.id
        if isinstance(expression, ast.Attribute):
            value = self._python_expr_name(expression.value)
            return f"{value}.{expression.attr}" if value else expression.attr
        if isinstance(expression, ast.Call):
            return self._python_expr_name(expression.func)
        if isinstance(expression, ast.Subscript):
            return self._python_expr_name(expression.value)
        return None

    def _target_name(self, target: ast.AST) -> str | None:
        if isinstance(target, ast.Name):
            return target.id
        if isinstance(target, ast.Attribute):
            return target.attr
        return None

    def _leftmost_name(self, expression: ast.AST) -> str | None:
        if isinstance(expression, ast.Name):
            return expression.id
        if isinstance(expression, ast.Attribute):
            return self._leftmost_name(expression.value)
        if isinstance(expression, ast.Call):
            return self._leftmost_name(expression.func)
        return None


class _PythonReferenceVisitor(ast.NodeVisitor):
    def __init__(self, root: ast.AST) -> None:
        self.root = root
        self.names: list[tuple[str, int]] = []
        self.attributes: list[tuple[str, str, int]] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if node is not self.root:
            return
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        if node is not self.root and not isinstance(self.root, ast.ClassDef):
            return
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        if node is not self.root and not isinstance(self.root, ast.ClassDef):
            return
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            self.names.append((node.id, node.lineno))

    def visit_Attribute(self, node: ast.Attribute) -> None:
        base = self._leftmost_name(node)
        if base:
            self.attributes.append((base, node.attr, node.lineno))
        self.generic_visit(node)

    def _leftmost_name(self, expression: ast.AST) -> str | None:
        if isinstance(expression, ast.Name):
            return expression.id
        if isinstance(expression, ast.Attribute):
            return self._leftmost_name(expression.value)
        if isinstance(expression, ast.Call):
            return self._leftmost_name(expression.func)
        return None
