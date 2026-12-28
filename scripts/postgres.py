"""Копия и восстановление базы.

Работает через программы PostgreSQL на этом компьютере, а если их нет, через те же программы
в контейнере базы: на Windows ставить ничего не нужно.
"""

import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from sqlalchemy import make_url

from app import config

BACKUPS = Path("backups")
_END = b"PostgreSQL database dump complete"
_CLEAN = b"DROP SCHEMA public CASCADE;\nCREATE SCHEMA public;\n"


class DatabaseToolError(Exception):
    """Понятная причина, по которой команда не выполнена."""


def backup(url: str, folder: Path = BACKUPS, prefix: str = "football") -> Path:
    """Сохраняет базу в новый файл. Недописанная копия под обычным именем не появится."""
    data = _run("pg_dump", url, "--no-owner", "--no-privileges")
    # Эту строку пишет pg_dump 17 и новее, а сервер 16 на ней остановил бы восстановление
    data = data.replace(b"SET transaction_timeout = 0;\n", b"", 1)
    _ensure_complete(data)
    folder.mkdir(exist_ok=True)
    name = f"{prefix}-{datetime.now(config.TIMEZONE):%Y-%m-%d-%H%M%S}.sql"
    part = folder / f"{name}.part"
    part.write_bytes(data)
    return part.rename(folder / name)


def restore(url: str, source: Path) -> None:
    """Заменяет содержимое базы копией. Одна транзакция: при ошибке база останется прежней."""
    data = source.read_bytes()
    _ensure_complete(data)
    options = ("--single-transaction", "--set=ON_ERROR_STOP=1", "--quiet", "--file=-")
    _run("psql", url, "--no-psqlrc", *options, stdin=_CLEAN + data)


def _ensure_complete(data: bytes) -> None:
    if _END not in data[-500:]:
        raise DatabaseToolError("Копия неполная или это не копия базы")


def _run(program: str, url: str, *options: str, stdin: bytes | None = None) -> bytes:
    command, environment = _command(program, url)
    result = subprocess.run(
        [*command, *options], input=stdin, capture_output=True, check=False, env=environment
    )
    if result.returncode != 0:
        reason = result.stderr.decode(errors="replace").strip()
        raise DatabaseToolError(f"{program} завершился с ошибкой:\n{reason}")
    return result.stdout


def _command(program: str, address: str) -> tuple[list[str], dict[str, str]]:
    url = make_url(address)
    login = [f"--username={url.username}", f"--dbname={url.database}"]
    if shutil.which(program):
        place = [f"--host={url.host}", f"--port={url.port or 5432}"]
        # Пароль передаётся не в командной строке: её видно в списке процессов
        return [program, *place, *login], {**os.environ, "PGPASSWORD": url.password or ""}
    if url.host in ("localhost", "127.0.0.1") and (url.port or 5432) == 5432:
        return ["docker", "compose", "exec", "-T", "db", program, *login], {**os.environ}
    raise DatabaseToolError(f"База не на этом компьютере, для неё нужна программа {program}")
