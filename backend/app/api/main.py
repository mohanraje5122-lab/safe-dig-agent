"""HTTP API. Run with: uvicorn app.api.main:app --port 8010"""
from __future__ import annotations

from pathlib import Path

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routers import admin, auth, manual_upload, monitor, orders
from app.core.config import BACKEND_ROOT, get_settings

app = FastAPI(title="SafeDig Agent API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origin_list, allow_methods=["*"], allow_headers=["*"])
app.include_router(auth.router)
app.include_router(orders.router)
app.include_router(monitor.router)
app.include_router(admin.router)
app.include_router(manual_upload.router)


@app.exception_handler(psycopg.errors.RaiseException)
def database_rule(_: Request, exc: psycopg.errors.RaiseException):
    return JSONResponse(status_code=400, content={"detail": exc.diag.message_primary})


@app.get("/api/health")
def health():
    return {"status": "ok"}


# In production the API also serves the built React app, so one port is enough.
_DIST = BACKEND_ROOT.parent / "frontend" / "dist"
if _DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        candidate = (_DIST / path).resolve()
        if path and candidate.is_file() and Path(_DIST.resolve()) in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(_DIST / "index.html")
