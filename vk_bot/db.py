"""Асинхронная обёртка над SQLite.

Выбран подход «соединение на операцию»: каждая операция (или транзакция)
открывает собственное соединение. Это исключает общий asyncio.Lock и
позволяет SQLite/WAL самим сериализовать запись.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Iterable, Sequence

import aiosqlite

logger = logging.getLogger(__name__)


class DatabaseError(RuntimeError):
    """Понятная ошибка доступа к локальной БД."""


def _is_locked(exc: BaseException) -> bool:
    return "locked" in str(exc).lower()


class Database:
    """Подключение к файлу SQLite и идемпотентная инициализация схемы."""

    def __init__(self, path: Path | str, schema_path: Path | str = Path("db/schema.sql")) -> None:
        self.path = Path(path)
        self.schema_path = Path(schema_path)

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[aiosqlite.Connection]:
        """Открыть соединение с включёнными внешними ключами."""

        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(str(self.path))
        conn.row_factory = aiosqlite.Row
        try:
            await conn.execute("PRAGMA foreign_keys = ON")
            await conn.execute("PRAGMA busy_timeout = 5000")
            yield conn
        finally:
            await conn.close()

    async def init(self) -> None:
        """Создать файл БД и применить схему (безопасно при повторном запуске)."""

        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            schema = self.schema_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise DatabaseError(f"Не найдена схема БД: {self.schema_path}") from exc

        conn = await aiosqlite.connect(str(self.path))
        try:
            await conn.execute("PRAGMA foreign_keys = ON")
            await conn.execute("PRAGMA busy_timeout = 5000")
            await conn.execute("PRAGMA journal_mode = WAL")
            await conn.executescript(schema)
            await conn.commit()
            async with conn.execute("PRAGMA user_version") as cursor:
                row = await cursor.fetchone()
            version = int(row[0]) if row else 0
            logger.info("База данных готова: %s (user_version=%s)", self.path, version)
        except aiosqlite.Error as exc:
            raise DatabaseError(f"Не удалось инициализировать БД: {exc}") from exc
        finally:
            await conn.close()

    async def _run(self, operation: Any) -> Any:
        """Выполнить операцию с одним повтором при database is locked."""

        for attempt in range(2):
            try:
                async with self.connect() as conn:
                    return await operation(conn)
            except aiosqlite.OperationalError as exc:
                if _is_locked(exc) and attempt == 0:
                    logger.warning("SQLite занят, повторяю запрос")
                    await asyncio.sleep(0.2)
                    continue
                raise
        raise DatabaseError("Не удалось выполнить запрос к БД")

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> int | None:
        """Выполнить INSERT/UPDATE/DELETE и вернуть lastrowid."""

        async def operation(conn: aiosqlite.Connection) -> int | None:
            cursor = await conn.execute(sql, params)
            await conn.commit()
            result = cursor.lastrowid
            await cursor.close()
            return result

        return await self._run(operation)

    async def executemany(self, sql: str, params: Iterable[Sequence[Any]]) -> None:
        async def operation(conn: aiosqlite.Connection) -> None:
            await conn.executemany(sql, list(params))
            await conn.commit()

        await self._run(operation)

    async def fetchone(self, sql: str, params: Sequence[Any] = ()) -> aiosqlite.Row | None:
        async def operation(conn: aiosqlite.Connection) -> aiosqlite.Row | None:
            async with conn.execute(sql, params) as cursor:
                return await cursor.fetchone()

        return await self._run(operation)

    async def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[aiosqlite.Row]:
        async def operation(conn: aiosqlite.Connection) -> list[aiosqlite.Row]:
            async with conn.execute(sql, params) as cursor:
                return list(await cursor.fetchall())

        return await self._run(operation)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        """Транзакция BEGIN IMMEDIATE с откатом при любом исключении."""

        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)

        conn: aiosqlite.Connection | None = None
        for attempt in range(2):
            conn = await aiosqlite.connect(str(self.path))
            conn.row_factory = aiosqlite.Row
            try:
                await conn.execute("PRAGMA foreign_keys = ON")
                await conn.execute("PRAGMA busy_timeout = 5000")
                await conn.execute("BEGIN IMMEDIATE")
                break
            except aiosqlite.OperationalError as exc:
                await conn.close()
                conn = None
                if _is_locked(exc) and attempt == 0:
                    logger.warning("SQLite занят, повторяю транзакцию")
                    await asyncio.sleep(0.2)
                    continue
                raise

        if conn is None:
            raise DatabaseError("Не удалось начать транзакцию")

        try:
            yield conn
            await conn.commit()
        except BaseException:
            await conn.rollback()
            raise
        finally:
            await conn.close()

    async def close(self) -> None:
        """Соединения открываются на операцию, закрывать нечего."""

        logger.debug("Соединения SQLite уже закрыты")
