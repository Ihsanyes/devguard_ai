from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


SEVERITY_ORDER = {
    Severity.CRITICAL: 0,
    Severity.HIGH: 1,
    Severity.MEDIUM: 2,
    Severity.LOW: 3,
}

DEFAULT_FLAKE8_FORMATTING_CODES = (
    "E101",
    "E111",
    "E112",
    "E113",
    "E114",
    "E115",
    "E116",
    "E117",
    "E121",
    "E122",
    "E123",
    "E124",
    "E125",
    "E126",
    "E127",
    "E128",
    "E129",
    "E131",
    "E133",
    "E201",
    "E202",
    "E203",
    "E211",
    "E221",
    "E222",
    "E223",
    "E224",
    "E225",
    "E226",
    "E227",
    "E228",
    "E231",
    "E241",
    "E242",
    "E251",
    "E261",
    "E262",
    "E265",
    "E266",
    "E271",
    "E272",
    "E273",
    "E274",
    "E275",
    "E301",
    "E302",
    "E303",
    "E304",
    "E305",
    "E306",
    "E501",
    "W291",
    "W292",
    "W293",
    "W391",
)

DEFAULT_MYPY_SUPPRESSED_IMPORT_MODULES = ("django", "rest_framework")
FLAKE8_FORMATTING_MESSAGE_TERMS = (
    "blank line",
    "blank lines",
    "line too long",
    "missing whitespace",
    "multiple spaces",
    "spacing",
    "unexpected spaces",
    "whitespace",
)


def normalize_severity(value: str | Severity | None) -> Severity:
    if isinstance(value, Severity):
        return value
    normalized = (value or "LOW").strip().upper()
    if normalized in {"ERROR", "FATAL"}:
        return Severity.HIGH
    if normalized in {"WARNING", "WARN"}:
        return Severity.MEDIUM
    if normalized in {"INFO", "INFORMATION"}:
        return Severity.LOW
    try:
        return Severity(normalized)
    except ValueError:
        return Severity.LOW


@dataclass(slots=True)
class Issue:
    severity: Severity
    issue_type: str
    message: str
    file_path: str | None = None
    line: int | None = None
    column: int | None = None
    reason: str = ""
    recommendation: str = ""
    code_suggestion: str | None = None
    source: str = "devguard"
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, payload: dict[str, Any], default_source: str = "ai") -> "Issue":
        return cls(
            severity=normalize_severity(payload.get("severity")),
            issue_type=str(payload.get("issue_type") or payload.get("type") or "Issue"),
            message=str(payload.get("message") or payload.get("explanation") or ""),
            file_path=payload.get("file_path") or payload.get("file"),
            line=_optional_int(payload.get("line")),
            column=_optional_int(payload.get("column")),
            reason=str(payload.get("reason") or payload.get("explanation") or ""),
            recommendation=str(payload.get("recommended_fix") or payload.get("recommendation") or ""),
            code_suggestion=payload.get("improved_code") or payload.get("code_suggestion"),
            source=str(payload.get("source") or default_source),
            metadata=dict(payload.get("metadata") or {}),
        )

    def dedupe_key(self) -> tuple[str, str | None, int | None, str]:
        return (self.source, self.file_path, self.line, self.message.strip().lower())

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity.value,
            "issue_type": self.issue_type,
            "message": self.message,
            "file_path": self.file_path,
            "line": self.line,
            "column": self.column,
            "reason": self.reason,
            "recommendation": self.recommendation,
            "code_suggestion": self.code_suggestion,
            "source": self.source,
            "metadata": self.metadata,
        }


@dataclass(frozen=True, slots=True)
class IssueFilterSettings:
    show_low_severity: bool = False
    ignore_migrations: bool = True
    ignore_formatting_flake8: bool = True
    suppress_django_drf_mypy_imports: bool = True
    actionable_only: bool = True
    preserve_high_critical: bool = True
    show_filter_summary: bool = False
    ignored_path_parts: tuple[str, ...] = ()
    flake8_formatting_codes: tuple[str, ...] = DEFAULT_FLAKE8_FORMATTING_CODES
    mypy_suppressed_import_modules: tuple[str, ...] = DEFAULT_MYPY_SUPPRESSED_IMPORT_MODULES


@dataclass(frozen=True, slots=True)
class IssueFilterResult:
    visible: list[Issue]
    suppressed_count: int


class IssueFilter:
    def __init__(self, settings: IssueFilterSettings | None = None) -> None:
        self.settings = settings or IssueFilterSettings()

    def apply(self, issues: list[Issue]) -> IssueFilterResult:
        visible = [issue for issue in issues if self.should_show(issue)]
        return IssueFilterResult(
            visible=visible,
            suppressed_count=len(issues) - len(visible),
        )

    def filter(self, issues: list[Issue]) -> list[Issue]:
        return self.apply(issues).visible

    def should_show(self, issue: Issue) -> bool:
        if self._is_ignored_path(issue):
            return False

        if (
            self.settings.preserve_high_critical
            and issue.severity in {Severity.HIGH, Severity.CRITICAL}
        ):
            return True

        if not self.settings.show_low_severity and issue.severity == Severity.LOW:
            return False

        if self.settings.ignore_formatting_flake8 and self._is_formatting_flake8(issue):
            return False

        if (
            self.settings.suppress_django_drf_mypy_imports
            and self._is_suppressed_mypy_import(issue)
        ):
            return False

        if self.settings.actionable_only and not self._is_actionable(issue):
            return False

        return True

    def describe(self) -> str:
        enabled: list[str] = []
        if not self.settings.show_low_severity:
            enabled.append("LOW hidden")
        if self.settings.ignore_migrations:
            enabled.append("migrations ignored")
        if self.settings.ignore_formatting_flake8:
            enabled.append("format-only flake8 ignored")
        if self.settings.suppress_django_drf_mypy_imports:
            enabled.append("Django/DRF mypy import noise suppressed")
        if self.settings.actionable_only:
            enabled.append("actionable only")
        return ", ".join(enabled) if enabled else "none"

    def _is_ignored_path(self, issue: Issue) -> bool:
        if not self.settings.ignore_migrations and not self.settings.ignored_path_parts:
            return False
        normalized_parts = _path_parts(issue.file_path)
        ignored = {part.lower() for part in self.settings.ignored_path_parts}
        if self.settings.ignore_migrations:
            ignored.add("migrations")
        return bool(normalized_parts & ignored)

    def _is_formatting_flake8(self, issue: Issue) -> bool:
        if issue.source.lower() != "flake8":
            return False
        code = issue.issue_type.upper().split()[0]
        if code in {item.upper() for item in self.settings.flake8_formatting_codes}:
            return True
        message = f"{issue.message} {issue.reason}".lower()
        return any(term in message for term in FLAKE8_FORMATTING_MESSAGE_TERMS)

    def _is_suppressed_mypy_import(self, issue: Issue) -> bool:
        if issue.source.lower() != "mypy":
            return False
        text = f"{issue.issue_type} {issue.message} {issue.reason}".lower()
        import_noise = (
            "import-not-found" in text
            or "cannot find implementation or library stub" in text
            or "missing library stubs" in text
            or "module is installed, but missing library stubs" in text
        )
        if not import_noise:
            return False
        modules = tuple(module.lower() for module in self.settings.mypy_suppressed_import_modules)
        return any(_mentions_module(text, module) for module in modules)

    def _is_actionable(self, issue: Issue) -> bool:
        if issue.recommendation.strip() or issue.code_suggestion:
            return True
        if issue.severity in {Severity.HIGH, Severity.CRITICAL}:
            return True
        if issue.source.lower() in {"bandit", "semgrep", "pylint", "mypy"}:
            return True
        return bool(issue.reason.strip())


def _path_parts(path: str | None) -> set[str]:
    if not path:
        return set()
    normalized = path.replace("\\", "/").lower()
    return {part for part in normalized.split("/") if part}


def _mentions_module(text: str, module: str) -> bool:
    return (
        f'"{module}"' in text
        or f"'{module}'" in text
        or f'module named "{module}"' in text
        or f"module named '{module}'" in text
        or f"module {module}" in text
    )


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def sort_issues(issues: list[Issue]) -> list[Issue]:
    return sorted(
        issues,
        key=lambda issue: (
            SEVERITY_ORDER.get(issue.severity, 99),
            issue.file_path or "",
            issue.line or 0,
            issue.source,
        ),
    )


def dedupe_issues(issues: list[Issue]) -> list[Issue]:
    seen: set[tuple[str, str | None, int | None, str]] = set()
    unique: list[Issue] = []
    for issue in issues:
        key = issue.dedupe_key()
        if key in seen:
            continue
        seen.add(key)
        unique.append(issue)
    return unique
