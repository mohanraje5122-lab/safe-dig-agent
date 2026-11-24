"""Upload Documents screen: a user adds documents by hand, then they follow the normal pipeline."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import JSONResponse

from app.api.deps import CurrentUser, get_repos, page_of, require
from app.repositories.stores import Repositories
from app.services.manual_upload import ManualUploadRejected, ManualUploadRequest, ManualUploadService, Person

router = APIRouter(prefix="/api/manual-uploads", tags=["manual upload"])
PERMISSION = "orders.manual_upload"


def get_service(repos: Repositories = Depends(get_repos)) -> ManualUploadService:
    return ManualUploadService(repos)


def _person(user: CurrentUser) -> Person:
    return Person(id=user.id, full_name=user.full_name, user_code=user.user_code)


def _may_choose_owner(user: CurrentUser) -> bool:
    """Administrators and Super Users see every user's orders, so they may upload for anyone."""
    return user.scope is None


def _owner(user: CurrentUser, owner_user_id: str | None, repos: Repositories) -> Person:
    if not owner_user_id or owner_user_id == user.id:
        return _person(user)
    if not _may_choose_owner(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only users who can see all orders may upload for someone else.")
    chosen = next((u for u in repos.users.assignable() if str(u["id"]) == owner_user_id), None)
    if chosen is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The chosen user does not exist or is inactive.")
    return Person(id=str(chosen["id"]), full_name=chosen["full_name"], user_code=chosen["user_code"])


def _refused(rejection: ManualUploadRejected) -> JSONResponse:
    return JSONResponse(status_code=rejection.http_status, content={"detail": rejection.message, "code": rejection.code, "printed_order_no": rejection.printed_order_no})


@router.get("/summary")
def summary(user: CurrentUser = Depends(require(PERMISSION)), repos: Repositories = Depends(get_repos), service: ManualUploadService = Depends(get_service)):
    choose = _may_choose_owner(user)
    owners = [{"id": str(u["id"]), "full_name": u["full_name"], "user_code": u["user_code"]} for u in repos.users.assignable()] if choose else []
    return {
        "counts": repos.manual_uploads.summary(user.scope),
        "max_upload_mb": service.max_upload_mb(),
        "uploader": {"id": user.id, "user_code": user.user_code, "full_name": user.full_name},
        "can_choose_owner": choose,
        "owners": owners,
    }


@router.get("")
def history(page: int = Query(1, ge=1), size: int = Query(10, ge=1, le=100), search: str | None = None,
            user: CurrentUser = Depends(require(PERMISSION)), repos: Repositories = Depends(get_repos)):
    return page_of(repos.manual_uploads.list(user.scope, search or None, page, size), page, size)


@router.post("")
def upload(file: UploadFile = File(...), order_no: str = Form(...), document_name: str | None = Form(None), owner_user_id: str | None = Form(None),
           user: CurrentUser = Depends(require(PERMISSION)), repos: Repositories = Depends(get_repos), service: ManualUploadService = Depends(get_service)):
    request = ManualUploadRequest(
        original_name=file.filename or "document.pdf", order_no=order_no.strip(), document_name=document_name,
        owner=_owner(user, owner_user_id, repos), actor=_person(user),
    )
    try:
        result = service.upload(request, file.file)
    except ManualUploadRejected as rejection:
        return _refused(rejection)
    return {"ok": True, "document_id": result.document_id, "order_no": result.order_no, "page_count": result.page_count, "printed_order_no": result.printed_order_no}


@router.delete("/{document_id}")
def delete(document_id: UUID, user: CurrentUser = Depends(require(PERMISSION)), service: ManualUploadService = Depends(get_service)):
    try:
        deleted = service.delete(str(document_id), _person(user), user.scope)
    except ManualUploadRejected as rejection:
        return _refused(rejection)
    return {"ok": True, "order_no": deleted["order_no"], "file": deleted["original_name"]}
