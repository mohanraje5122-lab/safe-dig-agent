"""Demo client: stands in for the customer's system during testing and demos.

It accepts the same uploads a real client endpoint would and shows what arrived.
Run with: uvicorn demo_client.app:app --port 8100   (from the project root)
"""
from __future__ import annotations

import base64
import json
import os
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse

STORE = Path(__file__).parent / "received"
MESSAGES = STORE / "_messages"
MESSAGES.mkdir(parents=True, exist_ok=True)
API_KEY = os.getenv("DEMO_CLIENT_API_KEY", "")

app = FastAPI(title="SafeDig Demo Client")


def _inside(base: Path, relative: str) -> Path:
    """Resolve a path taken from a request, refusing anything that escapes the store."""
    path = (base / relative).resolve()
    if base.resolve() not in path.parents:
        raise HTTPException(422, "Invalid file path")
    return path


@app.post("/api/safedig/upload")
async def receive(request: Request, x_api_key: str | None = Header(default=None)):
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(401, "Invalid API key")
    body = await request.json()
    if body.get("ping"):
        return {"status": "ok", "message": "Demo client is reachable"}
    if not body.get("orderNo") or not isinstance(body.get("documents"), list):
        raise HTTPException(422, "orderNo and documents are required")

    for document in body["documents"]:
        encoded = document.pop("fileBase64", None)
        if encoded:
            content = base64.b64decode(encoded)
            target = _inside(STORE, f"{document.get('storageFolder', '')}/{Path(document['fileName']).name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            document["receivedBytes"] = len(content)
            document["deliveredAs"] = "BASE64"
        else:
            document["deliveredAs"] = "PATH"
    body["receivedAt"] = datetime.now().isoformat(timespec="seconds")
    (MESSAGES / f"{Path(body['messageId']).name}.json").write_text(json.dumps(body, indent=2), encoding="utf-8")
    return {"status": "received", "orderNo": body["orderNo"], "documents": len(body["documents"])}


@app.get("/api/received")
def received():
    items = [json.loads(p.read_text(encoding="utf-8")) for p in MESSAGES.glob("*.json")]
    return sorted(items, key=lambda x: x["receivedAt"], reverse=True)


@app.get("/api/files/{file_path:path}")
def received_file(file_path: str):
    path = _inside(STORE, file_path)
    if not path.is_file() or path.suffix.lower() != ".pdf":
        raise HTTPException(404, "File not found")
    return FileResponse(path, media_type="application/pdf", content_disposition_type="inline")


@app.get("/", response_class=HTMLResponse)
def page():
    return (Path(__file__).parent / "index.html").read_text(encoding="utf-8")
