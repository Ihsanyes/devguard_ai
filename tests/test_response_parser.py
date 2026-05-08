from ai_engine.response_parser import ResponseParser


def test_parse_json_issues() -> None:
    parser = ResponseParser()
    issues = parser.parse_issues(
        '{"issues":[{"severity":"HIGH","issue_type":"Security","message":"Bad","line":4}]}',
        default_file="views.py",
    )

    assert len(issues) == 1
    assert issues[0].severity.value == "HIGH"
    assert issues[0].file_path == "views.py"
    assert issues[0].line == 4


def test_parse_fenced_json() -> None:
    parser = ResponseParser()
    issues = parser.parse_issues(
        '```json\n{"issues":[{"severity":"LOW","message":"Tiny"}]}\n```',
        default_file="x.py",
    )

    assert len(issues) == 1
    assert issues[0].file_path == "x.py"


def test_parse_bare_issue_array() -> None:
    parser = ResponseParser()
    issues = parser.parse_issues(
        '[{"severity":"MEDIUM","message":"Array form"}]',
        default_file="x.py",
    )

    assert len(issues) == 1
    assert issues[0].severity.value == "MEDIUM"
