"""Manual upload: a signed-in user adds a document by hand.

The document is checked like an intake file (PDF, size, duplicate), its printed
order number is compared with the one entered, and it then enters the normal
pipeline at RECEIVED, where the Classifier decides its type as it does for mail.

Responsibilities are split so each part can be replaced or tested alone:
- DocumentFiles: quarantine, file checks and storage (the Intake agent's tools)
- OrderNumberReader: reads the order number printed in the PDF
- ManualUploadLog: Intake log, agent run and audit trail
- ManualUploadService: the rules, in order
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol

import psycopg

from app.mcp_servers import pdf_server, storage_server
from app.mcp_servers.runtime import storage_dir
from app.repositories.stores import Repositories
from app.services.order_number import OrderNumberReader, PdfOrderNumberReader, normalise_order_no

SOURCE_TYPE = "MANUAL"
SOURCE_NAME = "Manual upload"
ORDER_NO_PATTERN = re.compile(r"^[A-Za-z0-9-]{4,30}$")
CHUNK_BYTES = 1024 * 1024


@dataclass(frozen=True)
class Person:
    id: str
    full_name: str
    user_code: str


@dataclass(frozen=True)
class ManualUploadRequest:
    original_name: str
    order_no: str
    document_name: str | None
    owner: Person          # whose document it is ("Uploaded by" on the screen)
    actor: Person          # who is signed in and pressed Upload

    @property
    def on_behalf(self) -> bool:
        return self.owner.id != self.actor.id


@dataclass(frozen=True)
class ManualUploadResult:
    document_id: str
    order_no: str
    page_count: int
    printed_order_no: str | None


class ManualUploadRejected(Exception):
    """A rule refused the file. ``code`` tells the screen what to offer next."""

    def __init__(self, code: str, message: str, outcome: str = "REJECTED", printed_order_no: str | None = None, http_status: int = 422):
        super().__init__(message)
        self.code, self.message, self.outcome = code, message, outcome
        self.printed_order_no, self.http_status = printed_order_no, http_status


class DocumentFiles(Protocol):
    def quarantine(self, stream: BinaryIO, original_name: str, max_bytes: int) -> tuple[Path, int]: ...
    def inspect(self, path: Path) -> dict: ...
    def sha256(self, path: Path) -> str: ...
    def store(self, path: Path, original_name: str, order_no: str) -> str: ...
    def discard(self, path: Path) -> None: ...


class StorageDocumentFiles:
    """The Intake agent's own PDF and storage tools, called in-process."""

    def quarantine(self, stream: BinaryIO, original_name: str, max_bytes: int) -> tuple[Path, int]:
        """Copy the upload to quarantine, stopping as soon as it passes the size limit."""
        target = storage_dir("quarantine") / f"{uuid.uuid4().hex}{Path(original_name).suffix.lower()}"
        size = 0
        with open(target, "wb") as out:
            while chunk := stream.read(CHUNK_BYTES):
                size += len(chunk)
                if size > max_bytes:
                    break
                out.write(chunk)
        if size > max_bytes:
            target.unlink(missing_ok=True)
            raise ManualUploadRejected("TOO_LARGE", f"File is larger than {max_bytes // (1024 * 1024)} MB.")
        return target, size

    def inspect(self, path: Path) -> dict: return pdf_server.inspect_pdf(str(path))
    def sha256(self, path: Path) -> str: return storage_server.file_sha256(str(path))["sha256"]
    def store(self, path: Path, original_name: str, order_no: str) -> str: return storage_server.promote_to_store(str(path), original_name, order_no)["path"]
    def discard(self, path: Path) -> None: storage_server.discard_file(str(path))


def sender_label(request: ManualUploadRequest) -> str:
    label = f"Manual upload: {request.owner.full_name}"
    return f"{label} (by {request.actor.full_name})" if request.on_behalf else label


class ManualUploadLog:
    """Every attempt goes to the Intake log and the audit trail; accepted files also get an Intake run."""

    INTAKE_AGENT = "Intake Agent"  # the Live Monitor shows the first pipeline step under this name

    def __init__(self, repos: Repositories):
        self.repos = repos

    def _event(self, request: ManualUploadRequest, size_bytes: int, outcome: str, reason: str) -> None:
        self.repos.intake.add_event(
            source_type=SOURCE_TYPE, source_id=request.owner.id, source_name=SOURCE_NAME, message_ref=f"{request.original_name}:{size_bytes}",
            file_name=request.original_name, sender=f"{request.actor.full_name} ({request.actor.user_code})", subject=f"Order {request.order_no}",
            outcome=outcome, reason=reason,
        )

    def _detail(self, request: ManualUploadRequest, **extra) -> dict:
        return {"file": request.original_name, "order_no": request.order_no, "owner": request.owner.user_code, **extra}

    def rejected(self, request: ManualUploadRequest, size_bytes: int, rejection: ManualUploadRejected) -> None:
        self._event(request, size_bytes, rejection.outcome, rejection.message)
        self.repos.audit.add(request.actor.id, "MANUAL_UPLOAD_REJECTED", request.order_no, self._detail(request, code=rejection.code, reason=rejection.message))

    def accepted(self, request: ManualUploadRequest, size_bytes: int, result: ManualUploadResult) -> None:
        printed = (f" Order number {result.printed_order_no} printed in the PDF matches." if result.printed_order_no
                   else " No order number printed in the PDF, so the entered one is used.")
        behalf = f" for {request.owner.full_name}" if request.on_behalf else ""
        self._event(request, size_bytes, "ACCEPTED", f"Stored as document {result.document_id}{behalf}.{printed}")
        run_id = self.repos.runs.start(result.document_id, self.INTAKE_AGENT)
        self.repos.runs.finish(run_id, "SUCCESS", f"Manual upload by {request.actor.full_name}{behalf}: {result.page_count} page(s), passed file checks.{printed}",
                               {"source": SOURCE_TYPE, "printed_order_no": result.printed_order_no})
        self.repos.audit.add(request.actor.id, "MANUAL_UPLOAD", result.document_id, self._detail(request))

    def deleted(self, actor: Person, document: dict) -> None:
        self.repos.audit.add(actor.id, "MANUAL_UPLOAD_DELETED", str(document["id"]), {"file": document["original_name"], "order_no": document["order_no"]})


class ManualUploadService:
    def __init__(self, repos: Repositories, files: DocumentFiles | None = None, reader: OrderNumberReader | None = None, log: ManualUploadLog | None = None):
        self.repos = repos
        self.files = files or StorageDocumentFiles()
        self.reader = reader or PdfOrderNumberReader()
        self.log = log or ManualUploadLog(repos)

    def max_upload_mb(self) -> int:
        return int(self.repos.settings.get("intake_rules")["max_attachment_mb"])

    # ------------------------------------------------------------------ upload
    def upload(self, request: ManualUploadRequest, stream: BinaryIO) -> ManualUploadResult:
        path, size = None, 0
        try:
            self._check_request(request)
            path, size = self.files.quarantine(stream, request.original_name, self.max_upload_mb() * 1024 * 1024)
            result = self._accept(request, path, size)
        except ManualUploadRejected as rejection:
            if path:
                self.files.discard(path)
            self.log.rejected(request, size, rejection)
            raise
        except Exception:
            if path:
                self.files.discard(path)
            raise
        self.log.accepted(request, size, result)
        return result

    @staticmethod
    def _check_request(request: ManualUploadRequest) -> None:
        if not ORDER_NO_PATTERN.match(request.order_no):
            raise ManualUploadRejected("INVALID_ORDER_NO", "Order number must be 4 to 30 letters, digits or hyphens.")
        if Path(request.original_name).suffix.lower() != ".pdf":
            raise ManualUploadRejected("NOT_PDF", "Only PDF files can be uploaded.")

    def _accept(self, request: ManualUploadRequest, path: Path, size: int) -> ManualUploadResult:
        inspection = self.files.inspect(path)
        if not inspection["valid"]:
            raise ManualUploadRejected("INVALID_PDF", inspection["reason"])

        printed = self.reader.read(str(path))
        if printed and normalise_order_no(printed) != normalise_order_no(request.order_no):
            raise ManualUploadRejected(
                "ORDER_MISMATCH", f"This document contains order number {printed}, which does not match the order number you entered ({request.order_no}).",
                printed_order_no=printed, http_status=409,
            )

        sha256 = self.files.sha256(path)
        if self.repos.documents.is_duplicate(sha256, request.order_no):
            raise self._duplicate(request.order_no)
        stored = self.files.store(path, request.original_name, request.order_no)
        try:
            document_id = self.repos.documents.create(
                order_no=request.order_no, owner_user_id=request.owner.id, source_type=SOURCE_TYPE, source_id=request.owner.id, source_ref=SOURCE_NAME,
                sender=sender_label(request), receiver=request.owner.user_code, original_name=request.original_name,
                document_name=(request.document_name or "").strip() or Path(request.original_name).stem, temp_path=stored,
                sha256=sha256, size_bytes=size, page_count=inspection["pages"],
            )
        except psycopg.errors.UniqueViolation:  # the same file arrived for this order a moment ago
            Path(stored).unlink(missing_ok=True)
            raise self._duplicate(request.order_no) from None
        return ManualUploadResult(str(document_id), request.order_no, inspection["pages"], printed)

    @staticmethod
    def _duplicate(order_no: str) -> ManualUploadRejected:
        return ManualUploadRejected("DUPLICATE", f"This exact file was already received for order {order_no}.", outcome="DUPLICATE", http_status=409)

    # ------------------------------------------------------------------ delete
    def delete(self, document_id: str, actor: Person, scope: str | None) -> dict:
        """Remove a manual upload that went wrong, so the right file can be uploaded.

        The database only deletes it when it is a manual upload this user may see, the agents
        have finished with it, and it is not queued for or already sent to the client.
        """
        deleted = self.repos.manual_uploads.delete_document(id=document_id, user_id=scope)
        if deleted is None:
            raise ManualUploadRejected("NOT_DELETABLE", "This document cannot be deleted. Only your manual uploads can be, once the agents have finished and before it is sent to the client.", http_status=409)
        Path(deleted["temp_path"]).unlink(missing_ok=True)
        self.log.deleted(actor, deleted)
        return deleted
