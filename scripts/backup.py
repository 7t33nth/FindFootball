"""Копия базы в папку backups: python -m scripts.backup."""

import sys

from app.config import DatabaseSettings
from scripts.postgres import DatabaseToolError, backup


def main() -> int:
    try:
        print(f"Копия сохранена: {backup(DatabaseSettings().database_url)}")
    except DatabaseToolError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
