"""Publisher agent: builds the client JSON and delivers it."""
from __future__ import annotations

import base64
import json
import logging
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from app.agents.activity import progress_reporter
from app.agents.base import AgentContext
from app.core.config import get_settings
from app.core.paths import order_folder

log = logging.getLogger(__name__)


def _iso(value):
    return value.isoformat() if isinstance(value, (date, datetime)) else value


def _json_default(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return str(value)


class PublisherAgent:
    name = "Publisher"

    def __init__(self, context: AgentContext):
        self.context = context
        self.repos = context.repos
        self.tools = context.tools

    def publish(self, documents: list[dict]) -> None:
        """Deliver one order's claimed documents as a single transaction with the client."""
        ids = [str(d["id"]) for d in documents]
        order_no = documents[0]["order_no"]
        triggered_by = documents[0]["upload_triggered_by"] or "SYSTEM"
        config = self.repos.uploads.integration()
        run_ids = [self.repos.runs.start(d["id"], self.name) for d in documents]
        self.tools.watcher = progress_reporter(self.repos, run_ids)
        payload_file: Path | None = None
        try:
            paths = self._deliver_files(documents) if config["upload_format"] == "PATH" else {}
            payload = self._payload(order_no, documents, config["upload_format"], paths)
            payload_file = Path(get_settings().storage_root) / "outbox" / f"{uuid.uuid4().hex}.json"
            payload_file.parent.mkdir(parents=True, exist_ok=True)
            payload_file.write_text(json.dumps(payload, default=_json_default), encoding="utf-8")
            result = self.tools.call("client", "post_payload", payload_path=str(payload_file))
        except Exception as exc:
            log.exception("Upload failed for order %s", order_no)
            result = {"ok": False, "http_status": None, "attempts": 1, "response": str(exc)[:2000]}
        finally:
            if payload_file:
                payload_file.unlink(missing_ok=True)

        status = "UPLOADED" if result["ok"] else "FAILED"
        self.repos.uploads.mark(ids, status, None if result["ok"] else result["response"])
        self.repos.uploads.add_log(
            order_no=order_no, document_ids=ids, upload_format=config["upload_format"], endpoint_url=config["endpoint_url"], status=status,
            http_status=result["http_status"], attempts=result["attempts"], response=result["response"], triggered_by=triggered_by,
        )
        summary = f"{status} via {config['upload_format']}, HTTP {result['http_status']}, {result['attempts']} attempt(s)."
        for run_id in run_ids:
            self.repos.runs.finish(run_id, "SUCCESS" if result["ok"] else "FAILED", summary, {"response": result["response"]}, self.tools.calls)

    def _deliver_files(self, documents: list[dict]) -> dict[str, str]:
        files = [{"source": d["temp_path"], "name": self._file_name(d), "folder": self._folder(d)} for d in documents]
        return self.tools.call("client", "deliver_files_to_receiver", files=files)["paths"]

    @staticmethod
    def _folder(document: dict) -> str:
        """The received date, not today's, so a retry lands in the same folder and matches our store."""
        return order_folder(document["order_no"], document["received_at"])

    @staticmethod
    def _file_name(document: dict) -> str:
        return f"{document['order_no']}_{document['doc_type']}_{str(document['id'])[:8]}.pdf"

    def _payload(self, order_no: str, documents: list[dict], upload_format: str, paths: dict[str, str]) -> dict:
        order = self.repos.orders.get(order_no) or {}
        lsbud = self.repos.orders.lsbud_owners(order_no)
        return {
            "messageId": str(uuid.uuid4()),
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "uploadFormat": upload_format,
            "orderNo": order_no,
            "order": {
                "lsbudReference": order.get("lsbud_ref"), "startDate": _iso(order.get("start_date")), "endDate": _iso(order.get("end_date")),
                "dateOfEnquiry": _iso(order.get("date_of_enquiry")), "siteLocation": order.get("site_location"),
            },
            "lsbudAssetOwners": [
                {"assetOwner": r["asset_owner"], "assetType": r["asset_type"], "phoneEmail": r["phone_email"], "emergencyOnly": r["emergency_only"], "status": r["status"]}
                for r in lsbud
            ],
            "documents": [self._document(d, upload_format, paths) for d in documents],
        }

    def _document(self, document: dict, upload_format: str, paths: dict[str, str]) -> dict:
        file_name = self._file_name(document)
        questions = self.repos.questions.for_document(document["id"])
        entry = {
            "documentId": str(document["id"]), "documentType": document["doc_type"], "documentName": document["document_name"] or document["original_name"],
            "fileName": file_name, "storageFolder": self._folder(document), "sha256": document["sha256"], "pageCount": document["page_count"], "assetOwner": document["asset_owner"],
            "dateRequested": _iso(document["date_requested"]), "schemeReference": document["scheme_ref"], "htpTeamRequired": document["htp_required"],
            "questions": [
                {"key": q["question_key"], "question": q["question"], "answer": q["final_answer"] or q["scan_answer"], "scannedAnswer": q["scan_answer"], "userConfirmed": q["user_decision"] is not None}
                for q in questions
            ],
        }
        if upload_format == "PATH":
            entry["filePath"] = paths[file_name]
        else:
            entry["fileBase64"] = base64.b64encode(Path(document["temp_path"]).read_bytes()).decode()
        return entry
