"""Команды разработки: python -m tasks check."""

import subprocess
import sys

PYTHON = sys.executable

CHECKS = [
    [PYTHON, "-m", "ruff", "check", "."],
    [PYTHON, "-m", "ruff", "format", "--check", "."],
    [PYTHON, "-m", "mypy"],
    [PYTHON, "-m", "pytest", "-q"],
]
FIXES = [
    [PYTHON, "-m", "ruff", "check", "--fix", "."],
    [PYTHON, "-m", "ruff", "format", "."],
]
COMMANDS = {"check": CHECKS, "fix": FIXES}


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        print(f"Команды: {', '.join(COMMANDS)}")
        return 2
    for command in COMMANDS[sys.argv[1]]:
        print(">", " ".join(command[1:]), flush=True)
        code = subprocess.run(command, check=False).returncode
        if code != 0:
            return code
    return 0


if __name__ == "__main__":
    sys.exit(main())
