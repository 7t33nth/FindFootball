"""Восстановление базы из копии: python -m scripts.restore backups/<файл>.sql."""

import argparse
import sys
from pathlib import Path

from sqlalchemy import make_url

from app.config import DatabaseSettings
from scripts.postgres import DatabaseToolError, backup, restore


def main() -> int:
    parser = argparse.ArgumentParser(description="Заменяет рабочую базу содержимым копии")
    parser.add_argument("file", type=Path, help="файл из папки backups")
    parser.add_argument("--yes", action="store_true", help="не переспрашивать")
    arguments = parser.parse_args()
    url = DatabaseSettings().database_url
    if not arguments.file.is_file():
        print(f"Нет файла {arguments.file}", file=sys.stderr)
        return 1
    print(f"Всё в базе {make_url(url).database} будет заменено копией {arguments.file}.")
    if not arguments.yes and input("Продолжить? Напиши «да»: ").strip().lower() != "да":
        print("Ничего не изменилось.")
        return 1
    try:
        # Своё имя, чтобы не затереть копию, из которой восстанавливаем
        print(f"Прежнее состояние сохранено: {backup(url, prefix='before-restore')}")
        restore(url, arguments.file)
    except DatabaseToolError as error:
        print(error, file=sys.stderr)
        return 1
    print("База восстановлена.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
