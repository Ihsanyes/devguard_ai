from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from shutil import which


@dataclass(slots=True)
class CommandResult:
    available: bool
    returncode: int
    stdout: str
    stderr: str
    message: str = ""


def run_tool(args: list[str], cwd: Path, timeout: int) -> CommandResult:
    executable = args[0]
    if which(executable) is None:
        return CommandResult(
            available=False,
            returncode=127,
            stdout="",
            stderr="",
            message=f"{executable} is not installed",
        )

    try:
        completed = subprocess.run(
            args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return CommandResult(
            available=True,
            returncode=124,
            stdout="",
            stderr="",
            message=f"{executable} timed out after {timeout}s",
        )

    return CommandResult(
        available=True,
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )

