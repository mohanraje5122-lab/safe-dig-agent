"""Thin gateway to PostgreSQL stored procedures."""
from __future__ import annotations

import re
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]*$")


class Database:
    """Calls procedures using named arguments, so argument order can never drift."""

    def __init__(self, conninfo: str, max_size: int = 10):
        self._pool = ConnectionPool(conninfo, min_size=1, max_size=max_size, open=True, kwargs={"row_factory": dict_row})

    def close(self) -> None:
        self._pool.close()

    @staticmethod
    def _statement(procedure: str, params: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        if not _IDENTIFIER.match(procedure):
            raise ValueError(f"Invalid procedure name: {procedure}")
        bound = {k: Jsonb(v) if isinstance(v, (dict, list)) else v for k, v in params.items()}
        arguments = ", ".join(f"p_{k} => %({k})s" for k in bound)
        return f"SELECT * FROM {procedure}({arguments})", bound

    def rows(self, procedure: str, **params: Any) -> list[dict]:
        sql, bound = self._statement(procedure, params)
        with self._pool.connection() as conn:
            return conn.execute(sql, bound).fetchall()

    def one(self, procedure: str, **params: Any) -> dict | None:
        result = self.rows(procedure, **params)
        return result[0] if result else None

    def scalar(self, procedure: str, **params: Any) -> Any:
        row = self.one(procedure, **params)
        return next(iter(row.values())) if row else None

    def execute(self, procedure: str, **params: Any) -> None:
        self.rows(procedure, **params)

    def run_script(self, sql: str) -> None:
        """Run a migration file. Only deployment scripts use this."""
        with self._pool.connection() as conn:
            conn.execute(sql)
