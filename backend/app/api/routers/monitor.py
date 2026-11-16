"""The Live Monitor: what every agent is doing right now."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app.agents.llm import SECRET_NAME
from app.api.deps import CurrentUser, current_user, get_repos
from app.repositories.stores import Repositories

router = APIRouter(prefix="/api", tags=["monitor"])
WORKER_ONLINE_SECONDS = 30
RECENT_DOCUMENTS = 12
FEED_ROWS = 15


@router.get("/monitor")
def monitor(user: CurrentUser = Depends(current_user), repos: Repositories = Depends(get_repos)):
    age = repos.monitor.worker_age()
    ai = repos.settings.get("ai_settings")
    return {
        "server_time": datetime.now(timezone.utc).isoformat(),
        "worker_online": age is not None and age < WORKER_ONLINE_SECONDS,
        "ai_enabled": bool(ai.get("enabled") and ai.get("endpoint") and repos.secrets.has(SECRET_NAME)),
        "counts": repos.monitor.counts(user.scope),
        "agents": repos.monitor.agents(user.scope),
        "latest": repos.monitor.latest(user.scope),
        "documents": repos.monitor.documents(user.scope, RECENT_DOCUMENTS),
        "feed": repos.monitor.feed(user.scope, FEED_ROWS),
    }
