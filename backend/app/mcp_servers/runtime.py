"""Shared start-up for MCP servers.

Servers read connection details and credentials from the database by id. Secrets
therefore never travel through tool arguments or reach the language model.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.core.config import get_settings
from app.core.db import Database
from app.repositories.stores import Repositories


@lru_cache
def repos() -> Repositories:
    return Repositories(Database(get_settings().database_url, max_size=3))


def storage_dir(*parts: str) -> Path:
    path = Path(get_settings().storage_root).joinpath(*parts)
    path.mkdir(parents=True, exist_ok=True)
    return path
