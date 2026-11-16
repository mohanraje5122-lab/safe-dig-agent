"""Request-scoped dependencies: repositories, current user and permission checks."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings
from app.core.db import Database
from app.core.security import decode_token
from app.repositories.stores import Repositories

_bearer = HTTPBearer(auto_error=False)


@lru_cache
def get_repos() -> Repositories:
    return Repositories(Database(get_settings().database_url))


@dataclass
class CurrentUser:
    id: str
    full_name: str
    email: str
    user_code: str
    role_code: str
    role_name: str
    must_change_password: bool
    permissions: set[str]

    def can(self, permission: str) -> bool:
        return permission in self.permissions

    @property
    def scope(self) -> str | None:
        """The user id to filter by, or None when this user may see everything."""
        return None if self.can("orders.view_all") else self.id


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer), repos: Repositories = Depends(get_repos)) -> CurrentUser:
    user_id = decode_token(credentials.credentials) if credentials else None
    row = repos.users.by_id(user_id) if user_id else None
    if row is None or not row["is_active"]:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.")
    return CurrentUser(
        id=str(row["id"]), full_name=row["full_name"], email=row["email"], user_code=row["user_code"], role_code=row["role_code"], role_name=row["role_name"],
        must_change_password=row["must_change_password"], permissions=repos.users.permissions(row["id"]),
    )


def require(permission: str):
    def checker(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        if not user.can(permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to do this.")
        return user

    return checker


def page_of(rows: list[dict], page: int, size: int) -> dict:
    total = rows[0]["total"] if rows else 0
    return {"items": [{k: v for k, v in r.items() if k != "total"} for r in rows], "total": total, "page": page, "size": size}
