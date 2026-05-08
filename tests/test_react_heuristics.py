from pathlib import Path

from react_intelligence.api_checker import ReactApiChecker
from react_intelligence.hook_checker import ReactHookChecker
from react_intelligence.render_checker import ReactRenderChecker


def test_async_use_effect_detection() -> None:
    checker = ReactHookChecker()
    issues = checker.analyze(Path("Widget.jsx"), "useEffect(async () => { await load(); }, [])", Path("."))

    assert issues
    assert issues[0].issue_type == "Async useEffect callback"


def test_local_storage_token_detection() -> None:
    checker = ReactApiChecker()
    issues = checker.analyze(Path("auth.tsx"), 'localStorage.setItem("token", token)', Path("."))

    assert issues
    assert issues[0].severity.value == "MEDIUM"


def test_state_update_during_render_detection() -> None:
    checker = ReactRenderChecker()
    code = """
function Counter() {
  const [count, setCount] = useState(0);
  setCount(1);
  return <div>{count}</div>;
}
"""
    issues = checker.analyze(Path("Counter.jsx"), code, Path("."))

    assert issues
    assert issues[0].severity.value == "HIGH"

