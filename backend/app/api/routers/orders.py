from __future__ import annotations

import re
from datetime import date

import pymupdf
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from app.api.deps import CurrentUser, current_user, get_repos, page_of, require
from app.core.paths import move_to_order_folder
from app.repositories.stores import Repositories

router = APIRouter(prefix="/api", tags=["orders"])
_ORDER_NUMBER = re.compile(r"^[A-Za-z0-9-]{4,40}$")  # the same shape a printed Scheme/Reference can take


class ConfirmRequest(BaseModel):
    is_correct: bool
    correct_answer: str | None = None
    comment: str | None = None
    page: int | None = None


class FieldsRequest(BaseModel):
    asset_owner: str | None = None
    date_requested: date | None = None
    scheme_ref: str | None = None
    order_no: str | None = None


class AssignRequest(BaseModel):
    order_no: str
    user_id: str


def _owned_document(document_id: str, user: CurrentUser, repos: Repositories) -> dict:
    document = repos.documents.get(document_id)
    # Hidden documents answer 404, so their existence is not revealed.
    if document is None or (user.scope and str(document["owner_user_id"]) != user.scope):
        raise HTTPException(404, "Document not found.")
    return document


@router.get("/config")
def ui_config(_: CurrentUser = Depends(current_user), repos: Repositories = Depends(get_repos)):
    upload = repos.settings.get("upload_settings")
    return {"upload_mode": upload["mode"], "require_confirmation": upload["require_confirmation"]}


@router.get("/dashboard/summary")
def dashboard_summary(user: CurrentUser = Depends(current_user), repos: Repositories = Depends(get_repos)):
    return repos.orders.dashboard_counts(user.scope)


@router.get("/dashboard/documents")
def dashboard_documents(page: int = Query(1, ge=1), size: int = Query(10, ge=1, le=100), search: str | None = None, doc_type: str | None = None, missing_order: bool = False,
                        user: CurrentUser = Depends(current_user), repos: Repositories = Depends(get_repos)):
    rows = repos.orders.dashboard_grid(user_id=user.scope, search=search or None, doc_type=doc_type or None, missing_order=missing_order, page=page, size=size)
    return page_of(rows, page, size)


@router.get("/orders")
def list_orders(page: int = Query(1, ge=1), size: int = Query(10, ge=1, le=100), search: str | None = None,
                user: CurrentUser = Depends(current_user), repos: Repositories = Depends(get_repos)):
    return page_of(repos.orders.list(user.scope, search or None, page, size), page, size)


@router.get("/orders/{order_no}")
def order_detail(order_no: str, user: CurrentUser = Depends(current_user), repos: Repositories = Depends(get_repos)):
    documents = repos.orders.documents(order_no, user.scope)
    if not documents:
        raise HTTPException(404, "Order not found.")
    for document in documents:
        document.pop("temp_path", None)
        document["questions"] = repos.questions.for_document(document["id"])
    return {
        "order": repos.orders.get(order_no),
        "documents": documents,
        "lsbud_owners": repos.orders.lsbud_owners(order_no),
        "validation_issues": repos.orders.validation_issues(order_no, user.scope),
        "agent_runs": repos.orders.agent_runs(order_no, user.scope),
        "upload_logs": page_of(repos.uploads.logs(order_no, 1, 50), 1, 50)["items"],
    }


@router.post("/orders/{order_no}/upload")
def upload_order(order_no: str, user: CurrentUser = Depends(require("orders.upload")), repos: Repositories = Depends(get_repos)):
    count = repos.uploads.queue(order_no, None, user.scope, user.full_name)
    if count == 0:
        raise HTTPException(400, "No document in this order is ready for upload.")
    repos.audit.add(user.id, "UPLOAD_ORDER", order_no, {"documents": count})
    return {"queued": count}


@router.get("/documents/{document_id}/file")
def document_file(document_id: str, user: CurrentUser = Depends(current_user), repos: Repositories = Depends(get_repos)):
    document = _owned_document(document_id, user, repos)
    return FileResponse(document["temp_path"], media_type="application/pdf", content_disposition_type="inline", filename=document["original_name"])


PAGE_IMAGE_DPI = 110      # sharp enough to read map labels, small enough to load quickly
PAGE_IMAGE_QUALITY = 82   # JPEG quality for the in-app page viewer
PAGE_CACHE = "private, max-age=3600"


@router.get("/documents/{document_id}/pages")
def document_pages(document_id: str, user: CurrentUser = Depends(current_user), repos: Repositories = Depends(get_repos)):
    """Page sizes in points, so the viewer can lay out every page before its image loads."""
    document = _owned_document(document_id, user, repos)
    with pymupdf.open(document["temp_path"]) as pdf:
        return {"pages": [{"width": round(p.rect.width), "height": round(p.rect.height)} for p in pdf]}


@router.get("/documents/{document_id}/pages/{number}")
def document_page_image(document_id: str, number: int, user: CurrentUser = Depends(current_user), repos: Repositories = Depends(get_repos)):
    """One page as a JPEG. The app shows these instead of the browser's PDF viewer, so pages always fit the panel."""
    document = _owned_document(document_id, user, repos)
    with pymupdf.open(document["temp_path"]) as pdf:
        if not 1 <= number <= pdf.page_count:
            raise HTTPException(404, "Page not found.")
        image = pdf[number - 1].get_pixmap(dpi=PAGE_IMAGE_DPI, alpha=False).tobytes("jpeg", jpg_quality=PAGE_IMAGE_QUALITY)
    return Response(image, media_type="image/jpeg", headers={"Cache-Control": PAGE_CACHE})


@router.post("/documents/{document_id}/upload")
def upload_document(document_id: str, user: CurrentUser = Depends(require("orders.upload")), repos: Repositories = Depends(get_repos)):
    document = _owned_document(document_id, user, repos)
    if repos.uploads.queue(document["order_no"], document_id, user.scope, user.full_name) == 0:
        raise HTTPException(400, "This document is not ready for upload.")
    repos.audit.add(user.id, "UPLOAD_DOCUMENT", document_id)
    return {"queued": 1}


@router.get("/documents/{document_id}/email")
def document_email(document_id: str, user: CurrentUser = Depends(current_user), repos: Repositories = Depends(get_repos)):
    _owned_document(document_id, user, repos)
    email = repos.documents.email(document_id)
    if email is None:
        raise HTTPException(404, "The original email was not saved for this document.")
    return {k: email[k] for k in ("subject", "sender", "recipients", "sent_at", "saved_at", "body", "attachment_names")}


@router.post("/documents/{document_id}/questions/{question_key}/confirm")
def confirm_question(document_id: str, question_key: str, body: ConfirmRequest, user: CurrentUser = Depends(require("orders.confirm")), repos: Repositories = Depends(get_repos)):
    document = _owned_document(document_id, user, repos)
    if document["upload_status"] in ("UPLOADED", "UPLOADING", "QUEUED"):
        raise HTTPException(409, "This document has already been sent for upload.")
    question = next((q for q in repos.questions.for_document(document_id) if q["question_key"] == question_key), None)
    if question is None:
        raise HTTPException(404, "Question not found.")
    if not body.is_correct:
        if body.correct_answer not in ("Yes", "No"):
            raise HTTPException(400, "Choose the correct answer.")
        if not (body.comment or "").strip():
            raise HTTPException(400, "A comment is required when the answer is wrong. Describe where the pipe or cable is.")
    elif question["scan_answer"] == "Unknown" and body.correct_answer not in ("Yes", "No"):
        raise HTTPException(400, "The scan could not answer this. Choose Yes or No.")
    repos.questions.confirm(document_id=document_id, question_key=question_key, is_correct=body.is_correct, correct_answer=body.correct_answer,
                            comment=(body.comment or "").strip() or None, page=body.page, user_id=user.id)
    repos.audit.add(user.id, "CONFIRM_QUESTION", document_id, {"question": question_key, "is_correct": body.is_correct})
    refreshed = repos.documents.get(document_id)
    return {"confirmation_status": refreshed["confirmation_status"], "upload_status": refreshed["upload_status"], "htp_required": refreshed["htp_required"]}


@router.post("/documents/{document_id}/questions/confirm-all")
def confirm_all_questions(document_id: str, user: CurrentUser = Depends(require("orders.confirm")), repos: Repositories = Depends(get_repos)):
    """Mark every question the reviewer has not answered yet as correct.

    Answers already given (Correct or Incorrect) are kept. Questions the scan could not
    answer ("Unknown") need a Yes or No, so they are left for the reviewer.
    """
    document = _owned_document(document_id, user, repos)
    if document["upload_status"] in ("UPLOADED", "UPLOADING", "QUEUED"):
        raise HTTPException(409, "This document has already been sent for upload.")
    open_questions = [q for q in repos.questions.for_document(document_id) if not q["user_decision"]]
    confirmable = [q for q in open_questions if q["scan_answer"] != "Unknown"]
    for question in confirmable:
        repos.questions.confirm(document_id=document_id, question_key=question["question_key"], is_correct=True, correct_answer=None,
                                comment=None, page=None, user_id=user.id)
    if confirmable:
        repos.audit.add(user.id, "CONFIRM_ALL_QUESTIONS", document_id, {"questions": [q["question_key"] for q in confirmable]})
    refreshed = repos.documents.get(document_id)
    return {"confirmed": len(confirmable), "needs_answer": len(open_questions) - len(confirmable),
            "confirmation_status": refreshed["confirmation_status"], "upload_status": refreshed["upload_status"]}


@router.put("/documents/{document_id}/fields")
def update_fields(document_id: str, body: FieldsRequest, user: CurrentUser = Depends(require("orders.confirm")), repos: Repositories = Depends(get_repos)):
    document = _owned_document(document_id, user, repos)
    repos.documents.update_fields(id=document_id, asset_owner=body.asset_owner, date_requested=body.date_requested, scheme_ref=body.scheme_ref, order_no=body.order_no)
    if body.order_no and body.order_no != document["order_no"]:
        repos.documents.set_path(id=document_id, temp_path=move_to_order_folder(document["temp_path"], body.order_no, document["received_at"]))
    repos.audit.add(user.id, "EDIT_FIELDS", document_id, body.model_dump(mode="json"))
    return {"ok": True}


def _assignable_users(user: CurrentUser, repos: Repositories) -> list[dict]:
    """Someone limited to their own documents can only keep a document for themselves."""
    return [u for u in repos.users.assignable() if not user.scope or str(u["id"]) == user.scope]


@router.get("/users/assignable")
def assignable_users(user: CurrentUser = Depends(require("orders.confirm")), repos: Repositories = Depends(get_repos)):
    return _assignable_users(user, repos)


@router.post("/documents/{document_id}/assign")
def assign_order(document_id: str, body: AssignRequest, user: CurrentUser = Depends(require("orders.confirm")), repos: Repositories = Depends(get_repos)):
    document = _owned_document(document_id, user, repos)
    order_no = body.order_no.strip()
    if document["order_no"]:
        raise HTTPException(409, f"This document already belongs to order {document['order_no']}.")
    if document["pipeline_stage"] not in ("DONE", "FAILED"):
        raise HTTPException(409, "This document is still being processed. Try again in a moment.")
    if not _ORDER_NUMBER.match(order_no):
        raise HTTPException(400, "Order number must be 4 to 40 letters, digits or hyphens.")
    if body.user_id not in {str(u["id"]) for u in _assignable_users(user, repos)}:
        raise HTTPException(400, "Choose a valid user.")
    if repos.documents.is_duplicate(document["sha256"], order_no):
        raise HTTPException(409, f"This exact file is already in order {order_no}.")
    # The file moves first: a document must never point at a path that no longer exists.
    repos.documents.set_path(id=document_id, temp_path=move_to_order_folder(document["temp_path"], order_no, document["received_at"]))
    repos.documents.assign_order(id=document_id, order_no=order_no, owner_user_id=body.user_id)
    if document["doc_type"] == "LSBUD":
        repos.orders.record_lsbud_enquiry(order_no, document["extracted"])
    repos.audit.add(user.id, "ASSIGN_ORDER", document_id, {"order_no": order_no, "user_id": body.user_id})
    return {"ok": True, "order_no": order_no}


@router.post("/documents/{document_id}/reprocess")
def reprocess(document_id: str, user: CurrentUser = Depends(require("orders.reprocess")), repos: Repositories = Depends(get_repos)):
    _owned_document(document_id, user, repos)
    repos.documents.reset(document_id)
    repos.audit.add(user.id, "REPROCESS", document_id)
    return {"ok": True}
