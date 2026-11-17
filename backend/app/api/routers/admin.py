from __future__ import annotations

from typing import Any, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from openai import OpenAIError
from pydantic import BaseModel, Field

from app.agents.llm import SECRET_NAME, LlmGateway
from app.api.deps import CurrentUser, current_user, get_repos, page_of, require
from app.core.security import generate_password, hash_password, password_problem
from app.mcp_servers import client_api_server, mailbox_server, storage_server
from app.repositories.stores import Repositories

router = APIRouter(prefix="/api/admin", tags=["admin"])
_SETTING_PERMISSION = {
    "upload_settings": "admin.integration", "intake_rules": "admin.intake", "classifier_rules": "admin.validation",
    "validation_rules": "admin.validation", "scan_profile": "admin.validation",
}


def _encrypt(repos: Repositories, secret: str | None) -> str | None:
    return repos.box.encrypt(secret) if secret else None


def _test(action) -> dict:
    """Connection tests report failures as data, so the UI can show the reason."""
    try:
        return {"ok": True, **action()}
    except Exception as exc:  # any connection failure is a result here, not a server fault
        return {"ok": False, "message": str(exc)[:500]}


# ------------------------------------------------------------------------ users
class UserCreate(BaseModel):
    user_code: str = Field(min_length=1, max_length=50, pattern=r"^[^_\s]+$")
    full_name: str = Field(min_length=1)
    email: str = Field(min_length=3)
    role_id: int
    password: str | None = None


class UserUpdate(BaseModel):
    user_code: str = Field(min_length=1, max_length=50, pattern=r"^[^_\s]+$")
    full_name: str
    email: str
    role_id: int
    is_active: bool


@router.get("/users")
def list_users(page: int = Query(1, ge=1), size: int = Query(10, ge=1, le=100), search: str | None = None, role_id: int | None = None, active: bool | None = None,
               _: CurrentUser = Depends(require("admin.users")), repos: Repositories = Depends(get_repos)):
    return page_of(repos.users.list(search or None, page, size, role_id, active), page, size)


@router.get("/users/generate-password")
def new_password(_: CurrentUser = Depends(require("admin.users"))):
    return {"password": generate_password()}


@router.post("/users")
def create_user(body: UserCreate, user: CurrentUser = Depends(require("admin.users")), repos: Repositories = Depends(get_repos)):
    password = body.password or generate_password()
    problem = password_problem(password)
    if problem:
        raise HTTPException(400, problem)
    try:
        user_id = repos.users.create(user_code=body.user_code, full_name=body.full_name, email=body.email.strip(), password_hash=hash_password(password), role_id=body.role_id, must_change=True)
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "That email or user ID is already in use.") from None
    repos.audit.add(user.id, "CREATE_USER", str(user_id), {"email": body.email})
    # The one moment the password is available in clear, for the admin to pass on.
    return {"id": user_id, "password": password}


@router.put("/users/{user_id}")
def update_user(user_id: str, body: UserUpdate, user: CurrentUser = Depends(require("admin.users")), repos: Repositories = Depends(get_repos)):
    if user_id == user.id and not body.is_active:
        raise HTTPException(400, "You cannot deactivate your own account.")
    try:
        repos.users.update(user_id=user_id, user_code=body.user_code, full_name=body.full_name, email=body.email.strip(), role_id=body.role_id, is_active=body.is_active)
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "That email or user ID is already in use.") from None
    repos.audit.add(user.id, "UPDATE_USER", user_id)
    return {"ok": True}


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: str, user: CurrentUser = Depends(require("admin.users")), repos: Repositories = Depends(get_repos)):
    password = generate_password()
    repos.users.set_password(user_id, hash_password(password), True)
    repos.audit.add(user.id, "RESET_PASSWORD", user_id)
    return {"password": password}


@router.get("/roles")
def roles(_: CurrentUser = Depends(require("admin.users")), repos: Repositories = Depends(get_repos)):
    return {"roles": repos.users.roles(), "permissions": repos.users.all_permissions()}


class RolePermissions(BaseModel):
    permissions: list[str]


@router.put("/roles/{role_id}/permissions")
def set_role_permissions(role_id: int, body: RolePermissions, user: CurrentUser = Depends(require("admin.users")), repos: Repositories = Depends(get_repos)):
    repos.users.set_role_permissions(role_id, body.permissions)
    repos.audit.add(user.id, "SET_ROLE_PERMISSIONS", str(role_id), {"permissions": body.permissions})
    return {"ok": True}


# -------------------------------------------------------------------- mailboxes
class MailboxBody(BaseModel):
    name: str = Field(min_length=1)
    provider: Literal["IMAP", "GRAPH"]
    email_address: str
    host: str | None = None
    port: int | None = None
    use_ssl: bool = True
    username: str | None = None
    tenant_id: str | None = None
    client_id: str | None = None
    mail_folder: str = "INBOX"
    secret: str | None = None
    assigned_user_id: str | None = None
    poll_seconds: int = Field(default=120, ge=30)
    is_enabled: bool = True


@router.get("/mailboxes")
def mailboxes(_: CurrentUser = Depends(require("admin.intake")), repos: Repositories = Depends(get_repos)):
    return repos.intake.mailboxes()


def _save_mailbox(mailbox_id: str | None, body: MailboxBody, user: CurrentUser, repos: Repositories):
    try:
        saved = repos.intake.save_mailbox(
            id=mailbox_id, name=body.name, provider=body.provider, email=body.email_address.strip(), host=body.host, port=body.port, use_ssl=body.use_ssl, username=body.username,
            tenant_id=body.tenant_id, client_id=body.client_id, mail_folder=body.mail_folder, secret=_encrypt(repos, body.secret),
            assigned_user_id=body.assigned_user_id or None, poll_seconds=body.poll_seconds, is_enabled=body.is_enabled,
        )
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "That email address is already being monitored.") from None
    repos.audit.add(user.id, "SAVE_MAILBOX", str(saved))
    return {"id": saved}


@router.post("/mailboxes")
def create_mailbox(body: MailboxBody, user: CurrentUser = Depends(require("admin.intake")), repos: Repositories = Depends(get_repos)):
    return _save_mailbox(None, body, user, repos)


@router.put("/mailboxes/{mailbox_id}")
def update_mailbox(mailbox_id: str, body: MailboxBody, user: CurrentUser = Depends(require("admin.intake")), repos: Repositories = Depends(get_repos)):
    return _save_mailbox(mailbox_id, body, user, repos)


@router.delete("/mailboxes/{mailbox_id}")
def delete_mailbox(mailbox_id: str, user: CurrentUser = Depends(require("admin.intake")), repos: Repositories = Depends(get_repos)):
    repos.intake.delete_mailbox(mailbox_id)
    repos.audit.add(user.id, "DELETE_MAILBOX", mailbox_id)
    return {"ok": True}


@router.post("/mailboxes/{mailbox_id}/test")
def test_mailbox(mailbox_id: str, _: CurrentUser = Depends(require("admin.intake"))):
    return _test(lambda: mailbox_server.test_mailbox(mailbox_id))


# ---------------------------------------------------------------------- folders
class FolderBody(BaseModel):
    name: str = Field(min_length=1)
    path: str = Field(min_length=1)
    username: str | None = None
    secret: str | None = None
    post_action: Literal["MOVE", "KEEP"] = "MOVE"
    poll_seconds: int = Field(default=60, ge=10)
    is_enabled: bool = True


@router.get("/folders")
def folders(_: CurrentUser = Depends(require("admin.intake")), repos: Repositories = Depends(get_repos)):
    return repos.intake.folders()


def _save_folder(folder_id: str | None, body: FolderBody, user: CurrentUser, repos: Repositories):
    try:
        saved = repos.intake.save_folder(id=folder_id, name=body.name, path=body.path.strip(), username=body.username or None, secret=_encrypt(repos, body.secret),
                                         post_action=body.post_action, poll_seconds=body.poll_seconds, is_enabled=body.is_enabled)
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "That path is already being monitored.") from None
    repos.audit.add(user.id, "SAVE_FOLDER", str(saved))
    return {"id": saved}


@router.post("/folders")
def create_folder(body: FolderBody, user: CurrentUser = Depends(require("admin.intake")), repos: Repositories = Depends(get_repos)):
    return _save_folder(None, body, user, repos)


@router.put("/folders/{folder_id}")
def update_folder(folder_id: str, body: FolderBody, user: CurrentUser = Depends(require("admin.intake")), repos: Repositories = Depends(get_repos)):
    return _save_folder(folder_id, body, user, repos)


@router.delete("/folders/{folder_id}")
def delete_folder(folder_id: str, user: CurrentUser = Depends(require("admin.intake")), repos: Repositories = Depends(get_repos)):
    repos.intake.delete_folder(folder_id)
    repos.audit.add(user.id, "DELETE_FOLDER", folder_id)
    return {"ok": True}


@router.post("/folders/{folder_id}/test")
def test_folder(folder_id: str, _: CurrentUser = Depends(require("admin.intake"))):
    return _test(lambda: storage_server.test_folder(folder_id))


# --------------------------------------------------------------------- settings
def _check_setting(key: str, user: CurrentUser) -> None:
    permission = _SETTING_PERMISSION.get(key)
    if permission is None:
        raise HTTPException(404, "Unknown setting.")
    if not user.can(permission):
        raise HTTPException(403, "You do not have permission to do this.")


@router.get("/settings/{key}")
def get_setting(key: str, user: CurrentUser = Depends(current_user), repos: Repositories = Depends(get_repos)):
    _check_setting(key, user)
    return repos.settings.get(key)


@router.put("/settings/{key}")
def put_setting(key: str, body: dict[str, Any], user: CurrentUser = Depends(current_user), repos: Repositories = Depends(get_repos)):
    _check_setting(key, user)
    repos.settings.set(key, body, user.id)
    repos.audit.add(user.id, "UPDATE_SETTING", key)
    return {"ok": True}


class QuestionBody(BaseModel):
    id: int | None = None
    doc_type: str
    question_key: str = Field(min_length=1)
    question: str = Field(min_length=1)
    guidance: str = ""
    signals: list[str] = []
    needs_vision: bool = False
    triggers_htp: bool = True
    sort_order: int = 0
    is_active: bool = True


@router.get("/questions")
def questions(_: CurrentUser = Depends(require("admin.validation")), repos: Repositories = Depends(get_repos)):
    return repos.questions.definitions(None, active_only=False)


@router.post("/questions")
def save_question(body: QuestionBody, user: CurrentUser = Depends(require("admin.validation")), repos: Repositories = Depends(get_repos)):
    saved = repos.questions.save_definition(**body.model_dump())
    repos.audit.add(user.id, "SAVE_QUESTION", body.question_key)
    return {"id": saved}


class QuestionActive(BaseModel):
    is_active: bool


@router.put("/questions/{question_id}/active")
def set_question_active(question_id: int, body: QuestionActive, user: CurrentUser = Depends(require("admin.validation")), repos: Repositories = Depends(get_repos)):
    repos.questions.set_definition_active(question_id, body.is_active)
    repos.audit.add(user.id, "ENABLE_QUESTION" if body.is_active else "DISABLE_QUESTION", str(question_id))
    return {"ok": True}


@router.delete("/questions/{question_id}")
def delete_question(question_id: int, user: CurrentUser = Depends(require("admin.validation")), repos: Repositories = Depends(get_repos)):
    repos.questions.delete_definition(question_id)
    repos.audit.add(user.id, "DELETE_QUESTION", str(question_id))
    return {"ok": True}


# --------------------------------------------------------------------- AI config
class AiBody(BaseModel):
    enabled: bool
    provider: Literal["AZURE", "OPENAI_COMPATIBLE"] = "AZURE"
    endpoint: str = ""
    supports_images: bool = True
    deployment: str = "gpt-4o"
    api_version: str = "2024-02-15-preview"
    max_tool_calls: int = Field(default=6, ge=0, le=20)
    max_vision_pages: int = Field(default=12, ge=1, le=100)
    min_vision_confidence: float = Field(default=0.6, ge=0, le=1)
    feedback_examples: int = Field(default=8, ge=0, le=30)
    api_key: str | None = None


@router.get("/ai")
def get_ai(_: CurrentUser = Depends(require("admin.ai")), repos: Repositories = Depends(get_repos)):
    return {**repos.settings.get("ai_settings"), "has_api_key": repos.secrets.has(SECRET_NAME)}


@router.put("/ai")
def put_ai(body: AiBody, user: CurrentUser = Depends(require("admin.ai")), repos: Repositories = Depends(get_repos)):
    if body.api_key:
        repos.secrets.set(SECRET_NAME, body.api_key)
    repos.settings.set("ai_settings", body.model_dump(exclude={"api_key"}), user.id)
    repos.audit.add(user.id, "UPDATE_AI_SETTINGS")
    return {"ok": True}


@router.post("/ai/test")
def test_ai(_: CurrentUser = Depends(require("admin.ai")), repos: Repositories = Depends(get_repos)):
    gateway = LlmGateway(repos)
    if not gateway.available:
        return {"ok": False, "message": "AI is disabled, or the endpoint or API key is missing."}
    try:
        reply = gateway.chat([{"role": "user", "content": "Reply with the single word OK."}])
    except OpenAIError as exc:
        return {"ok": False, "message": str(exc)[:500]}
    return {"ok": True, "message": f"Connected. Model replied: {reply.message.content}"}


# ------------------------------------------------------------------ integration
class IntegrationBody(BaseModel):
    upload_format: Literal["BASE64", "PATH"]
    endpoint_url: str | None = None
    auth_type: Literal["NONE", "BEARER", "API_KEY", "BASIC"] = "NONE"
    auth_header: str = "X-Api-Key"
    auth_username: str | None = None
    auth_secret: str | None = None
    timeout_seconds: int = Field(default=60, ge=5, le=600)
    max_retries: int = Field(default=3, ge=1, le=10)
    receiver_path: str | None = None
    receiver_username: str | None = None
    receiver_secret: str | None = None
    db_type: str | None = None
    db_host: str | None = None
    db_port: int | None = None
    db_name: str | None = None
    db_username: str | None = None
    db_secret: str | None = None


_INTEGRATION_SECRETS = ("auth_secret_ciphertext", "receiver_secret_ciphertext", "db_secret_ciphertext")


@router.get("/integration")
def get_integration(_: CurrentUser = Depends(require("admin.integration")), repos: Repositories = Depends(get_repos)):
    row = repos.uploads.integration()
    masked = {k: v for k, v in row.items() if k not in _INTEGRATION_SECRETS}
    return {**masked, "has_auth_secret": bool(row["auth_secret_ciphertext"]), "has_receiver_secret": bool(row["receiver_secret_ciphertext"]), "has_db_secret": bool(row["db_secret_ciphertext"])}


@router.put("/integration")
def put_integration(body: IntegrationBody, user: CurrentUser = Depends(require("admin.integration")), repos: Repositories = Depends(get_repos)):
    data = body.model_dump()
    for field in ("auth_secret", "receiver_secret", "db_secret"):
        data[field] = _encrypt(repos, data[field])
    repos.uploads.save_integration(**data)
    repos.audit.add(user.id, "UPDATE_INTEGRATION")
    return {"ok": True}


@router.post("/integration/test-endpoint")
def test_endpoint(_: CurrentUser = Depends(require("admin.integration"))):
    def action():
        result = client_api_server.test_endpoint()
        return {"message": f"HTTP {result['http_status']}: {result['response'][:200]}"}

    return _test(action)


@router.post("/integration/test-receiver")
def test_receiver(_: CurrentUser = Depends(require("admin.integration"))):
    return _test(client_api_server.test_receiver_path)


# ------------------------------------------------------------------ asset owners
class OwnerBody(BaseModel):
    id: int | None = None
    name: str = Field(min_length=1)
    aliases: list[str] = []
    asset_type: str | None = None
    is_active: bool = True


@router.get("/asset-owners/{doc_type}")
def asset_owners(doc_type: str, _: CurrentUser = Depends(require("admin.meta")), repos: Repositories = Depends(get_repos)):
    return repos.owners.list(doc_type)


@router.post("/asset-owners/{doc_type}")
def save_owner(doc_type: str, body: OwnerBody, user: CurrentUser = Depends(require("admin.meta")), repos: Repositories = Depends(get_repos)):
    try:
        repos.owners.save(doc_type=doc_type, **body.model_dump())
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "That asset owner already exists.") from None
    repos.audit.add(user.id, "SAVE_ASSET_OWNER", doc_type, {"name": body.name})
    return {"ok": True}


# ------------------------------------------------------------------------- logs
@router.get("/logs/intake")
def intake_logs(page: int = Query(1, ge=1), size: int = Query(15, ge=1, le=100), outcome: str | None = None, _: CurrentUser = Depends(require("admin.logs")), repos: Repositories = Depends(get_repos)):
    return page_of(repos.intake.events(outcome or None, page, size), page, size)


@router.get("/logs/uploads")
def upload_logs(page: int = Query(1, ge=1), size: int = Query(15, ge=1, le=100), _: CurrentUser = Depends(require("admin.logs")), repos: Repositories = Depends(get_repos)):
    return page_of(repos.uploads.logs(None, page, size), page, size)


@router.get("/logs/audit")
def audit_logs(page: int = Query(1, ge=1), size: int = Query(15, ge=1, le=100), _: CurrentUser = Depends(require("admin.logs")), repos: Repositories = Depends(get_repos)):
    return page_of(repos.audit.list(page, size), page, size)
