"""Repositories: one narrow class per aggregate, each only calling stored procedures."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.core.db import Database
from app.core.defaults import DEFAULTS
from app.core.security import SecretBox


class _Repository:
    def __init__(self, db: Database):
        self.db = db


class UserRepository(_Repository):
    def by_email(self, email: str): return self.db.one("sp_user_get_by_email", email=email)
    def by_id(self, user_id: str): return self.db.one("sp_user_get_by_id", user_id=user_id)
    def find_owner(self, user_code=None, email=None): return self.db.scalar("sp_user_find_owner", user_code=user_code, email=email)
    def permissions(self, user_id: str) -> set[str]: return {r["code"] for r in self.db.rows("sp_user_permissions", user_id=user_id)}
    def list(self, search, page, size, role_id=None, is_active=None):
        return self.db.rows("sp_user_list", search=search, page=page, size=size, role_id=role_id, is_active=is_active)
    def create(self, **kw): return self.db.scalar("sp_user_create", **kw)
    def update(self, **kw): self.db.execute("sp_user_update", **kw)
    def set_password(self, user_id, password_hash, must_change): self.db.execute("sp_user_set_password", user_id=user_id, password_hash=password_hash, must_change=must_change)
    def touch_login(self, user_id): self.db.execute("sp_user_touch_login", user_id=user_id)
    def count(self) -> int: return self.db.scalar("sp_user_count")
    def assignable(self): return self.db.rows("sp_user_assignable")
    def roles(self): return self.db.rows("sp_role_list")
    def role_id(self, code): return self.db.scalar("sp_role_id_by_code", code=code)
    def all_permissions(self): return self.db.rows("sp_permission_list")
    def set_role_permissions(self, role_id, permissions): self.db.execute("sp_role_set_permissions", role_id=role_id, permissions=permissions)


class SettingsRepository(_Repository):
    def get(self, key: str) -> dict:
        stored = self.db.scalar("sp_setting_get", key=key)
        return stored if stored is not None else DEFAULTS[key]

    def set(self, key: str, value: dict, user_id=None): self.db.execute("sp_setting_set", key=key, value=value, user_id=user_id)
    def seed(self, key: str, value: dict): self.db.execute("sp_setting_seed", key=key, value=value)


class SecretRepository(_Repository):
    def __init__(self, db: Database, box: SecretBox):
        super().__init__(db)
        self.box = box

    def get(self, name: str) -> str | None: return self.box.decrypt(self.db.scalar("sp_secret_get", name=name))
    def has(self, name: str) -> bool: return self.db.scalar("sp_secret_get", name=name) is not None
    def set(self, name: str, plain: str): self.db.execute("sp_secret_set", name=name, ciphertext=self.box.encrypt(plain))


class IntakeRepository(_Repository):
    def mailboxes(self): return self.db.rows("sp_mailbox_list")
    def mailbox(self, mailbox_id): return self.db.one("sp_mailbox_get", id=mailbox_id)
    def mailboxes_due(self): return self.db.rows("sp_mailbox_due")
    def save_mailbox(self, **kw): return self.db.scalar("sp_mailbox_save", **kw)
    def delete_mailbox(self, mailbox_id): self.db.execute("sp_mailbox_delete", id=mailbox_id)
    def mailbox_status(self, mailbox_id, status, error=None): self.db.execute("sp_mailbox_status", id=mailbox_id, status=status, error=error)

    def folders(self): return self.db.rows("sp_folder_list")
    def folder(self, folder_id): return self.db.one("sp_folder_get", id=folder_id)
    def folders_due(self): return self.db.rows("sp_folder_due")
    def save_folder(self, **kw): return self.db.scalar("sp_folder_save", **kw)
    def delete_folder(self, folder_id): self.db.execute("sp_folder_delete", id=folder_id)
    def folder_status(self, folder_id, status, error=None): self.db.execute("sp_folder_status", id=folder_id, status=status, error=error)

    def add_event(self, **kw): self.db.execute("sp_intake_event_add", **kw)
    def save_email(self, **kw): self.db.execute("sp_email_message_save", **kw)
    def message_seen(self, source_id, message_ref) -> bool: return bool(self.db.scalar("sp_intake_message_seen", source_id=source_id, message_ref=message_ref))
    def events(self, outcome, page, size): return self.db.rows("sp_intake_event_list", outcome=outcome, page=page, size=size)


class DocumentRepository(_Repository):
    def get(self, document_id): return self.db.one("sp_document_get", id=document_id)
    def is_duplicate(self, sha256, order_no) -> bool: return bool(self.db.scalar("sp_document_is_duplicate", sha256=sha256, order_no=order_no))
    def create(self, **kw): return self.db.scalar("sp_document_create", **kw)
    def claim(self, stages: list[str], lock_minutes: int, max_attempts: int): return self.db.one("sp_document_claim", stages=stages, lock_minutes=lock_minutes, max_attempts=max_attempts)
    def advance(self, document_id, stage): self.db.execute("sp_document_advance", id=document_id, stage=stage)
    def release_with_error(self, document_id, error, terminal): self.db.execute("sp_document_release_with_error", id=document_id, error=error, terminal=terminal)
    def reset(self, document_id): self.db.execute("sp_document_reset", id=document_id)
    def set_classification(self, **kw): self.db.execute("sp_document_set_classification", **kw)
    def set_ocr_status(self, document_id, status): self.db.execute("sp_document_set_ocr_status", id=document_id, status=status)
    def set_analysis(self, **kw): self.db.execute("sp_document_set_analysis", **kw)
    def update_fields(self, **kw): self.db.execute("sp_document_update_fields", **kw)
    def set_path(self, **kw): self.db.execute("sp_document_set_path", **kw)
    def set_order(self, **kw): self.db.execute("sp_document_set_order", **kw)
    def assign_order(self, **kw): self.db.execute("sp_document_assign_order", **kw)
    def delete(self, document_id): self.db.execute("sp_document_delete", id=document_id)
    def email(self, document_id): return self.db.one("sp_document_email", id=document_id)
    def set_validation(self, **kw): self.db.execute("sp_validation_replace", **kw)
    def validation_issues(self, document_id): return self.db.rows("sp_validation_list", document_id=document_id)


class OrderRepository(_Repository):
    def get(self, order_no): return self.db.one("sp_order_get", order_no=order_no)
    def set_enquiry(self, **kw): self.db.execute("sp_order_set_enquiry", **kw)

    def record_lsbud_enquiry(self, order_no, fields: dict) -> None:
        """Copy the enquiry details an LSBUD analysis extracted onto its order."""
        timestamp = fields.get("_enquiry_timestamp")
        self.set_enquiry(order_no=order_no, lsbud_ref=fields.get("lsbud_ref"), start=fields.get("start_date"), end=fields.get("end_date"),
                         enquiry=datetime.fromisoformat(timestamp) if timestamp else None, site=fields.get("site_location"))

    def list(self, user_id, search, page, size): return self.db.rows("sp_order_list", user_id=user_id, search=search, page=page, size=size)
    def documents(self, order_no, user_id=None): return self.db.rows("sp_order_documents", order_no=order_no, user_id=user_id)
    def agent_runs(self, order_no, user_id=None): return self.db.rows("sp_order_agent_runs", order_no=order_no, user_id=user_id)
    def validation_issues(self, order_no, user_id=None): return self.db.rows("sp_order_validation_issues", order_no=order_no, user_id=user_id)
    def dashboard_counts(self, user_id): return self.db.one("sp_dashboard_counts", user_id=user_id)
    def dashboard_grid(self, **kw): return self.db.rows("sp_dashboard_grid", **kw)
    def lsbud_owners(self, order_no): return self.db.rows("sp_job_lsbud_owner_list", order_no=order_no)
    def replace_lsbud_owners(self, document_id, order_no, rows): self.db.execute("sp_job_lsbud_owner_replace", document_id=document_id, order_no=order_no, rows=rows)


class QuestionRepository(_Repository):
    def definitions(self, doc_type=None, active_only=True): return self.db.rows("sp_question_def_list", doc_type=doc_type, active_only=active_only)
    def save_definition(self, **kw): return self.db.scalar("sp_question_def_save", **kw)
    def set_definition_active(self, definition_id, is_active): self.db.execute("sp_question_def_set_active", id=definition_id, is_active=is_active)
    def delete_definition(self, definition_id): self.db.execute("sp_question_def_delete", id=definition_id)
    def replace(self, document_id, rows): self.db.execute("sp_document_questions_replace", document_id=document_id, rows=rows)
    def for_document(self, document_id): return self.db.rows("sp_document_questions_list", document_id=document_id)
    def recompute_htp(self, document_id): return self.db.scalar("sp_document_recompute_htp", document_id=document_id)
    def confirm(self, **kw): self.db.execute("sp_document_question_confirm", **kw)
    def feedback(self, question_key, asset_owner, limit): return self.db.rows("sp_feedback_recent", question_key=question_key, asset_owner=asset_owner, limit=limit)


class AssetOwnerRepository(_Repository):
    def list(self, doc_type): return self.db.rows("sp_asset_owner_list", doc_type=doc_type)
    def save(self, **kw): self.db.execute("sp_asset_owner_save", **kw)
    def learn(self, doc_type, name, asset_type) -> bool: return bool(self.db.scalar("sp_asset_owner_learn", doc_type=doc_type, name=name, asset_type=asset_type))


class AgentRunRepository(_Repository):
    def start(self, document_id, agent) -> int: return self.db.scalar("sp_agent_run_start", document_id=document_id, agent=agent)
    def progress(self, run_id, action, tool, tool_calls): self.db.execute("sp_agent_run_progress", run_id=run_id, action=action, tool=tool, tool_calls=tool_calls)
    def discard(self, run_id): self.db.execute("sp_agent_run_discard", run_id=run_id)

    def finish(self, run_id, status, summary, detail: dict[str, Any], tool_calls=0, llm_tokens=0):
        self.db.execute("sp_agent_run_finish", run_id=run_id, status=status, summary=summary[:2000], detail=detail, tool_calls=tool_calls, llm_tokens=llm_tokens)


class MonitorRepository(_Repository):
    """The read side of the Live Monitor. Every query is scoped to what the user may see."""

    def heartbeat(self): self.db.execute("sp_setting_set", key="worker_heartbeat", value={}, user_id=None)
    def worker_age(self) -> int | None: return self.db.scalar("sp_monitor_worker_age")
    def counts(self, user_id): return self.db.one("sp_monitor_counts", user_id=user_id)
    def agents(self, user_id): return self.db.rows("sp_monitor_agents", user_id=user_id)
    def latest(self, user_id): return self.db.rows("sp_monitor_latest", user_id=user_id)
    def feed(self, user_id, limit): return self.db.rows("sp_monitor_feed", user_id=user_id, limit=limit)
    def documents(self, user_id, limit): return self.db.rows("sp_monitor_documents", user_id=user_id, limit=limit)
    def document_page(self, user_id, search, page, size): return self.db.rows("sp_monitor_document_page", user_id=user_id, search=search, page=page, size=size)


class UploadRepository(_Repository):
    def integration(self): return self.db.one("sp_integration_get")
    def save_integration(self, **kw): self.db.execute("sp_integration_save", **kw)
    def queue(self, order_no, document_id, user_id, triggered_by) -> int: return self.db.scalar("sp_upload_queue", order_no=order_no, document_id=document_id, user_id=user_id, triggered_by=triggered_by)
    def queue_all_ready(self) -> int: return self.db.scalar("sp_upload_queue_all_ready")
    def claim_next(self): return self.db.rows("sp_upload_claim_next")
    def mark(self, document_ids, status, error=None): self.db.execute("sp_upload_mark", document_ids=document_ids, status=status, error=error)
    def add_log(self, **kw): self.db.execute("sp_upload_log_add", **kw)
    def logs(self, order_no, page, size): return self.db.rows("sp_upload_log_list", order_no=order_no, page=page, size=size)


class AuditRepository(_Repository):
    def add(self, user_id, action, entity=None, detail=None): self.db.execute("sp_audit_add", user_id=user_id, action=action, entity=entity, detail=detail or {})
    def list(self, page, size): return self.db.rows("sp_audit_list", page=page, size=size)


class ManualUploadRepository(_Repository):
    """Documents a user uploaded by hand on the Upload Documents screen."""

    def list(self, user_id, search, page, size): return self.db.rows("sp_manual_upload_list", user_id=user_id, search=search, page=page, size=size)
    def delete_document(self, **kw): return self.db.one("sp_manual_document_delete", **kw)
    def summary(self, user_id): return self.db.one("sp_manual_upload_summary", user_id=user_id)


class Repositories:
    """Everything an agent or service might need, wired once."""

    def __init__(self, db: Database):
        self.db = db
        self.box = SecretBox()
        self.users = UserRepository(db)
        self.settings = SettingsRepository(db)
        self.secrets = SecretRepository(db, self.box)
        self.intake = IntakeRepository(db)
        self.documents = DocumentRepository(db)
        self.orders = OrderRepository(db)
        self.questions = QuestionRepository(db)
        self.owners = AssetOwnerRepository(db)
        self.runs = AgentRunRepository(db)
        self.monitor = MonitorRepository(db)
        self.uploads = UploadRepository(db)
        self.audit = AuditRepository(db)
        self.manual_uploads = ManualUploadRepository(db)
