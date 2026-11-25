"""Intake agent: watches mailboxes and folders, screens what arrives, stores what is valid."""
from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from app.agents.activity import progress_reporter
from app.agents.base import AgentContext, SubRun

log = logging.getLogger(__name__)

_SPAM_PROMPT = (
    "You screen email for a utility-plan processing system. Legitimate mail is a plan response, "
    "enquiry confirmation or a forward of one, usually from LinesearchbeforeUdig or a network operator. "
    'Reply with JSON: {"spam": true|false, "reason": "short reason"}.'
)


@dataclass
class Screening:
    accepted: bool
    outcome: str
    reason: str


def _domain(address: str) -> str:
    return address.rsplit("@", 1)[-1].lower() if "@" in address else ""


class MailScreen:
    """Decides whether a message should be processed at all."""

    def __init__(self, rules: dict):
        self.rules = rules

    def relevant(self, message: dict) -> Screening:
        if not re.search(self.rules["subject_regex"], message["subject"], re.I):
            return Screening(False, "IGNORED", "Subject does not match the configured Safe Dig pattern.")
        for pattern in self.rules.get("body_required_regex", []):
            if not re.search(pattern, message["body"], re.I | re.S):
                return Screening(False, "IGNORED", f"Body does not match required pattern: {pattern}")
        if not message["attachments"]:
            return Screening(False, "IGNORED", "No attachments.")
        return Screening(True, "ACCEPTED", "")

    def spam(self, message: dict) -> Screening:
        domain = _domain(message["sender"])
        allowed = [d.lower() for d in self.rules.get("allowed_sender_domains", [])]
        if domain in [d.lower() for d in self.rules.get("blocked_sender_domains", [])]:
            return Screening(False, "REJECTED", f"Sender domain {domain} is blocked.")
        if allowed and domain not in allowed:
            return Screening(False, "REJECTED", f"Sender domain {domain} is not on the allowed list.")
        if message.get("spam_flag", "").strip().upper() == "YES":
            return Screening(False, "REJECTED", "Mail server flagged this message as spam.")
        if self.rules.get("reject_failed_authentication", True) and re.search(r"\b(dmarc|spf|dkim)=fail\b", message.get("auth_results", ""), re.I):
            return Screening(False, "REJECTED", "Sender authentication (SPF, DKIM or DMARC) failed.")
        text = f"{message['subject']} {message['body']}".lower()
        hit = next((k for k in self.rules.get("blocked_keywords", []) if k.lower() in text), None)
        if hit:
            return Screening(False, "REJECTED", f"Contains blocked phrase: {hit}")
        return Screening(True, "ACCEPTED", "")


class IntakeAgent:
    name = "Intake Agent"

    def __init__(self, context: AgentContext):
        self.context = context
        self.repos = context.repos
        self.tools = context.tools

    @contextmanager
    def _check(self) -> Iterator[SubRun]:
        """Show a mailbox or folder check as live. It is only kept if it found something."""
        run_id = self.repos.runs.start(None, self.name)
        calls = self.tools.calls
        self.tools.watcher = progress_reporter(self.repos, [run_id])
        run = SubRun()
        try:
            yield run
        finally:
            self.tools.watcher = None
            if run.summary:
                self.repos.runs.finish(run_id, run.status, run.summary, {}, self.tools.calls - calls)
            else:
                self.repos.runs.discard(run_id)

    # ------------------------------------------------------------------- email
    def poll_mailbox(self, mailbox: dict) -> None:
        mailbox_id = str(mailbox["id"])
        try:
            with self._check() as check:
                rules = self.repos.settings.get("intake_rules")
                # Only mail with the Safe Dig subject is fetched. Other mail is left alone and not logged.
                messages = self.tools.call("mailbox", "fetch_new_messages", mailbox_id=mailbox_id, subject_regex=rules["subject_regex"])["messages"]
                for message in messages:
                    self._handle_message(mailbox, message, rules)
                if messages:
                    check.summary = f"Mailbox {mailbox['name']}: {len(messages)} new message(s) screened."
            self.repos.intake.mailbox_status(mailbox_id, f"OK: {len(messages)} new message(s)")
        except Exception as exc:
            log.exception("Mailbox %s failed", mailbox["name"])
            self.repos.intake.mailbox_status(mailbox_id, "ERROR", str(exc)[:1000])

    def _handle_message(self, mailbox: dict, message: dict, rules: dict) -> None:
        screen = MailScreen(rules)
        common = {"source_type": "EMAIL", "source_id": str(mailbox["id"]), "source_name": mailbox["name"], "message_ref": message["ref"],
                  "sender": message["sender"], "subject": message["subject"][:500]}

        verdict = screen.relevant(message)
        if verdict.accepted:
            verdict = screen.spam(message)
        if verdict.accepted:
            verdict = self._llm_spam_check(message, rules)
        if not verdict.accepted:
            self.repos.intake.add_event(file_name=None, outcome=verdict.outcome, reason=verdict.reason, **common)
            self._discard(message["attachments"])
            return

        receiver = self._receiver(mailbox, message)
        owner = self._owner_for_mail(mailbox, message)
        self.repos.intake.save_email(
            source_id=common["source_id"], message_ref=message["ref"], subject=message["subject"], sender=message["sender"], recipients=message["recipients"],
            sent_at=message["sent_at"], body=message["body"], attachment_names=[a["name"] for a in message["attachments"]],
        )
        for attachment in message["attachments"]:
            # Each attachment stands alone. Its order number is read from its own PDF (Scheme/Reference), never the email.
            self._ingest(
                path=attachment["path"], original_name=attachment["name"], document_name=Path(attachment["name"]).stem,
                order_no=None, owner=owner, sender=message["sender"], receiver=receiver, rules=rules, common=common,
                source_ref=message["ref"],
            )

    def _llm_spam_check(self, message: dict, rules: dict) -> Screening:
        if not (rules.get("use_llm_for_spam") and self.context.llm.available):
            return Screening(True, "ACCEPTED", "")
        try:
            attachment_names = ", ".join(a["name"] for a in message["attachments"])
            user = f"From: {message['sender']}\nSubject: {message['subject']}\nAttachments: {attachment_names}\n\n{message['body'][:4000]}"
            answer, tokens = self.context.llm.ask_json(_SPAM_PROMPT, user)
            self.context.tokens_used += tokens
        except Exception:  # a model outage must not stop mail that passed the rules
            log.warning("LLM spam check unavailable", exc_info=True)
            return Screening(True, "ACCEPTED", "")
        if answer.get("spam"):
            return Screening(False, "REJECTED", f"AI spam check: {answer.get('reason', 'flagged as spam')}")
        return Screening(True, "ACCEPTED", "")

    def _owner_for_mail(self, mailbox: dict, message: dict):
        for address in [str(mailbox["email_address"]), *message["recipients"]]:
            owner = self.repos.users.find_owner(email=address)
            if owner:
                return owner
        return mailbox["assigned_user_id"]

    @staticmethod
    def _receiver(mailbox: dict, message: dict) -> str:
        address = str(mailbox["email_address"]).lower()
        return next((r for r in message["recipients"] if r.lower() == address), address)

    # ----------------------------------------------------------------- folders
    def poll_folder(self, folder: dict) -> None:
        folder_id = str(folder["id"])
        try:
            rules = self.repos.settings.get("intake_rules")
            with self._check() as check:
                files = self.tools.call("storage", "list_stable_files", folder_id=folder_id, stable_seconds=rules["folder_stable_seconds"])["files"]
                for file in files:
                    self._handle_file(folder, file, rules)
                if files:
                    check.summary = f"Folder {folder['name']}: {len(files)} file(s) picked up."
            self.repos.intake.folder_status(folder_id, f"OK: {len(files)} file(s)")
        except Exception as exc:
            log.exception("Folder %s failed", folder["name"])
            self.repos.intake.folder_status(folder_id, "ERROR", str(exc)[:1000])

    def _handle_file(self, folder: dict, file: dict, rules: dict) -> None:
        folder_id = str(folder["id"])
        name = file["name"]
        common = {"source_type": "FOLDER", "source_id": folder_id, "source_name": folder["name"], "message_ref": f"{name}:{file['size']}",
                  "sender": "Folder intake", "subject": None}
        if folder["post_action"] == "KEEP" and self.repos.intake.message_seen(folder_id, common["message_ref"]):
            return

        match = re.match(rules["folder_name_regex"], Path(name).stem)
        if not match:
            self.repos.intake.add_event(file_name=name, outcome="REJECTED", reason="File name must be OrderNo_DocumentName_UserId.", **common)
            self.tools.call("storage", "finish_folder_file", folder_id=folder_id, name=name, accepted=False)
            return

        owner = self.repos.users.find_owner(user_code=match["user"])
        staged = self.tools.call("storage", "stage_folder_file", folder_id=folder_id, name=name)
        accepted = self._ingest(
            path=staged["path"], original_name=name, document_name=match["name"].replace("_", " "), order_no=match["order"], owner=owner,
            sender=f"Folder: {folder['name']}", receiver=match["user"], rules=rules, common=common, source_ref=str(folder["path"]),
        )
        self.tools.call("storage", "finish_folder_file", folder_id=folder_id, name=name, accepted=accepted)

    # ----------------------------------------------------------------- shared
    def _ingest(self, *, path, original_name, document_name, order_no, owner, sender, receiver, rules, common, source_ref) -> bool:
        def refuse(outcome: str, reason: str) -> bool:
            self.repos.intake.add_event(file_name=original_name, outcome=outcome, reason=reason, **common)
            self.tools.call("storage", "discard_file", path=path)
            return False

        extension = Path(original_name).suffix.lstrip(".").lower()
        if extension not in [e.lower() for e in rules["allowed_extensions"]]:
            return refuse("IGNORED", f"File type .{extension} is not accepted.")
        size = Path(path).stat().st_size
        if size > rules["max_attachment_mb"] * 1024 * 1024:
            return refuse("REJECTED", f"File is larger than {rules['max_attachment_mb']} MB.")
        inspection = self.tools.call("pdf", "inspect_pdf", path=path)
        if not inspection["valid"]:
            return refuse("REJECTED", inspection["reason"])
        sha256 = self.tools.call("storage", "file_sha256", path=path)["sha256"]
        # An email's order is not known yet, so the Validator makes this check for email documents.
        if order_no and self.repos.documents.is_duplicate(sha256, order_no):
            return refuse("DUPLICATE", "This exact file was already received for this order.")

        stored = self.tools.call("storage", "promote_to_store", path=path, original_name=original_name, order_no=order_no)
        document_id = self.repos.documents.create(
            order_no=order_no, owner_user_id=owner, source_type=common["source_type"], source_id=common["source_id"], source_ref=source_ref,
            sender=sender, receiver=receiver, original_name=original_name, document_name=document_name, temp_path=stored["path"],
            sha256=sha256, size_bytes=size, page_count=inspection["pages"],
        )
        reason = f"Stored as document {document_id}." + ("" if owner else " No matching user: visible to administrators only.")
        self.repos.intake.add_event(file_name=original_name, outcome="ACCEPTED", reason=reason, **common)
        run_id = self.repos.runs.start(document_id, self.name)
        self.repos.runs.finish(run_id, "SUCCESS", f"Accepted from {common['source_type'].lower()}: {inspection['pages']} page(s), passed file checks.", {"sha256": sha256})
        return True

    def _discard(self, attachments: list[dict]) -> None:
        for attachment in attachments:
            self.tools.call("storage", "discard_file", path=attachment["path"])
