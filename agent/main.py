from __future__ import annotations

import argparse
from pathlib import Path

from agent.config import Settings
from agent.runtime import DevGuardAgent
from agent.startup import prepare_runtime, startup_message


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="DevGuard AI local coding assistant")
    parser.add_argument("project", nargs="?", default=".", help="Project folder to analyze")
    parser.add_argument("--once", action="store_true", help="Analyze current project files once")
    parser.add_argument("--no-ai", action="store_true", help="Disable OpenAI analysis")
    parser.add_argument(
        "--traceback",
        type=Path,
        help="Analyze a traceback text file instead of watching code changes",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    settings = Settings.from_env(Path(args.project))
    if args.no_ai:
        settings = settings.with_ai(False)

    prepare_runtime(settings)
    print(startup_message(settings))

    agent = DevGuardAgent(settings)
    if args.traceback:
        traceback_text = args.traceback.read_text(encoding="utf-8", errors="replace")
        agent.analyze_traceback_text(traceback_text)
    elif args.once:
        agent.analyze_project_once()
    else:
        agent.watch()


if __name__ == "__main__":
    main()

