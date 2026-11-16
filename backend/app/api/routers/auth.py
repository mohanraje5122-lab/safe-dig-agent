from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.deps import CurrentUser, current_user, get_repos
from app.core.security import create_token, hash_password, password_problem, verify_password
from app.repositories.stores import Repositories

router = APIRouter(prefix="/api/auth", tags=["auth"])
# Compared against when the email is unknown, so timing does not reveal valid accounts.
_DUMMY_HASH = hash_password("timing-equaliser")


class LoginRequest(BaseModel):
    email: str
    password: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


def _profile(user: CurrentUser) -> dict:
    return {"id": user.id, "full_name": user.full_name, "email": user.email, "user_code": user.user_code, "role": user.role_name,
            "must_change_password": user.must_change_password, "permissions": sorted(user.permissions)}


@router.post("/login")
def login(body: LoginRequest, repos: Repositories = Depends(get_repos)):
    row = repos.users.by_email(body.email.strip())
    valid = verify_password(body.password, row["password_hash"] if row else _DUMMY_HASH)
    if not row or not valid or not row["is_active"]:
        raise HTTPException(401, "Email or password is incorrect.")
    repos.users.touch_login(row["id"])
    repos.audit.add(row["id"], "LOGIN")
    return {"token": create_token(str(row["id"]))}


@router.get("/me")
def me(user: CurrentUser = Depends(current_user)):
    return _profile(user)


@router.post("/change-password")
def change_password(body: ChangePasswordRequest, user: CurrentUser = Depends(current_user), repos: Repositories = Depends(get_repos)):
    row = repos.users.by_id(user.id)
    if not verify_password(body.current_password, row["password_hash"]):
        raise HTTPException(400, "Current password is incorrect.")
    problem = password_problem(body.new_password)
    if problem:
        raise HTTPException(400, problem)
    repos.users.set_password(user.id, hash_password(body.new_password), False)
    repos.audit.add(user.id, "CHANGE_PASSWORD")
    return {"ok": True}
