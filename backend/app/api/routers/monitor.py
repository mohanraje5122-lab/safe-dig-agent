"""The Live Monitor: what every agent is doing right now."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query

from app.agents.llm import SECRET_NAME
from app.api.deps import CurrentUser, current_user, get_repos, page_of
from app.repositories.stores import Repositories

router = APIRouter(prefix="/api", tags=["monitor"])
WORKER_ONLINE_SECONDS = 30
RECENT_DOCUMENTS = 10
FEED_ROWS = 15


@router.get("/monitor")
def monitor(doc_page: int = Query(1, ge=1), doc_size: int = Query(RECENT_DOCUMENTS, ge=1, le=50), doc_search: str | None = None,
            user: CurrentUser = Depends(current_user), repos: Repositories = Depends(get_repos)):
    rows = repos.monitor.document_page(user.scope, (doc_search or "").strip() or None, doc_page, doc_size)
    documents = page_of(rows, doc_page, doc_size)
    age = repos.monitor.worker_age()
    ai = repos.settings.get("ai_settings")
    return {
        "server_time": datetime.now(timezone.utc).isoformat(),
        "worker_online": age is not None and age < WORKER_ONLINE_SECONDS,
        "ai_enabled": bool(ai.get("enabled") and ai.get("endpoint") and repos.secrets.has(SECRET_NAME)),
        "counts": repos.monitor.counts(user.scope),
        "agents": repos.monitor.agents(user.scope),
        "latest": repos.monitor.latest(user.scope),
        "documents": documents["items"],
        "documents_page": {"page": documents["page"], "size": documents["size"], "total": documents["total"]},
        "feed": repos.monitor.feed(user.scope, FEED_ROWS),
    }
