from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

from agent.config import Settings
from analyzers.base import AnalyzerOutcome
from analyzers.static_pipeline import StaticAnalyzerPipeline
from core.issues import Issue, IssueFilter, IssueFilterSettings, Severity


def make_issue(
    severity: Severity,
    issue_type: str = "Issue",
    message: str = "Something actionable",
    file_path: str = "app/views.py",
    source: str = "devguard",
    recommendation: str = "Fix it.",
) -> Issue:
    return Issue(
        severity=severity,
        issue_type=issue_type,
        message=message,
        file_path=file_path,
        source=source,
        recommendation=recommendation,
    )


def test_default_filter_hides_low_and_keeps_high() -> None:
    issue_filter = IssueFilter()
    low = make_issue(Severity.LOW)
    high = make_issue(Severity.HIGH)

    assert issue_filter.filter([low, high]) == [high]


def test_low_severity_can_be_enabled() -> None:
    issue_filter = IssueFilter(IssueFilterSettings(show_low_severity=True))
    low = make_issue(Severity.LOW)

    assert issue_filter.filter([low]) == [low]


def test_migrations_are_ignored_even_for_critical_issues() -> None:
    issue_filter = IssueFilter()
    critical = make_issue(
        Severity.CRITICAL,
        file_path="billing/migrations/0001_initial.py",
    )

    assert issue_filter.filter([critical]) == []


def test_formatting_only_flake8_is_hidden_but_high_is_preserved() -> None:
    issue_filter = IssueFilter()
    medium_formatting = make_issue(
        Severity.MEDIUM,
        issue_type="E501",
        message="line too long",
        source="flake8",
    )
    high_formatting = make_issue(
        Severity.HIGH,
        issue_type="E501",
        message="line too long",
        source="flake8",
    )

    assert issue_filter.filter([medium_formatting, high_formatting]) == [high_formatting]


def test_mypy_django_and_drf_import_noise_is_suppressed() -> None:
    issue_filter = IssueFilter(IssueFilterSettings(show_low_severity=True))
    django_import = make_issue(
        Severity.MEDIUM,
        issue_type="import-not-found",
        message='Cannot find implementation or library stub for module named "django"',
        source="mypy",
    )
    drf_import = make_issue(
        Severity.MEDIUM,
        issue_type="import-not-found",
        message='Cannot find implementation or library stub for module named "rest_framework"',
        source="mypy",
    )
    other_import = make_issue(
        Severity.MEDIUM,
        issue_type="import-not-found",
        message='Cannot find implementation or library stub for module named "stripe"',
        source="mypy",
    )

    assert issue_filter.filter([django_import, drf_import, other_import]) == [other_import]


def test_config_reads_filter_settings_from_environment() -> None:
    previous = {
        "DEVGUARD_SHOW_LOW_SEVERITY": os.environ.get("DEVGUARD_SHOW_LOW_SEVERITY"),
        "DEVGUARD_IGNORE_FORMATTING_FLAKE8": os.environ.get("DEVGUARD_IGNORE_FORMATTING_FLAKE8"),
        "DEVGUARD_IGNORED_ISSUE_PATH_PARTS": os.environ.get("DEVGUARD_IGNORED_ISSUE_PATH_PARTS"),
    }
    os.environ["DEVGUARD_SHOW_LOW_SEVERITY"] = "true"
    os.environ["DEVGUARD_IGNORE_FORMATTING_FLAKE8"] = "false"
    os.environ["DEVGUARD_IGNORED_ISSUE_PATH_PARTS"] = "generated,snapshots"

    try:
        settings = Settings.from_env(Path("."))
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    assert settings.issue_filter.show_low_severity is True
    assert settings.issue_filter.ignore_formatting_flake8 is False
    assert settings.issue_filter.ignored_path_parts == ("generated", "snapshots")


def test_static_pipeline_applies_issue_filter() -> None:
    settings = replace(
        Settings.from_env(Path(".")),
        enabled_static_analyzers=(),
        issue_filter=IssueFilterSettings(),
    )
    pipeline = StaticAnalyzerPipeline(settings)
    low = make_issue(Severity.LOW)
    high = make_issue(Severity.HIGH)
    pipeline.analyzers = [FakeAnalyzer([low, high])]  # type: ignore[list-item]

    assert pipeline.analyze(Path("app/views.py")) == [high]


class FakeAnalyzer:
    tool_name = "fake"

    def __init__(self, issues: list[Issue]) -> None:
        self.issues = issues

    def analyze(self, path: Path) -> AnalyzerOutcome:
        return AnalyzerOutcome(self.tool_name, issues=self.issues)

